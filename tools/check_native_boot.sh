#!/usr/bin/env bash
# Build a disposable guest on the hosted Linux runner. Never reboot the host.
set -euo pipefail
test "${RUNNER_ENVIRONMENT:-}" = github-hosted
test "$(uname -m)" = x86_64
tmp=$(mktemp -d)
sudo apt-get update -qq
sudo apt-get install -y --no-install-recommends qemu-system-x86
mkdir "$tmp/input"
cp dist/*.deb "$tmp/input/server.deb"
cp tools/check_native_service.py tools/check_native_guest.py "$tmp/input/"
cat > "$tmp/input/qa.service" <<'UNIT'
[Unit]
Description=Offline guest acceptance
After=network.target
[Service]
Type=oneshot
StandardOutput=journal+console
StandardError=journal+console
ExecStart=/usr/bin/python3 -u /opt/qa/check_native_guest.py
ExecStopPost=/usr/bin/systemctl --no-block poweroff
TimeoutStartSec=300
[Install]
WantedBy=multi-user.target
UNIT
docker build -q -t cc-qa-root -f - "$tmp/input" <<'BUILD'
FROM ubuntu:24.04
ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update -qq && apt-get install -y --no-install-recommends systemd-sysv dbus e2fsprogs linux-image-virtual initramfs-tools python3 adduser openssl tzdata util-linux && apt-get clean
COPY . /opt/qa/
RUN touch /opt/qa/guest && cp /opt/qa/qa.service /etc/systemd/system/ && systemctl enable qa.service && systemctl set-default multi-user.target
BUILD
# Keep the guest root inside Docker. Only the boot files and filesystem image leave it.
docker run --rm --network none -v "$tmp:/out" cc-qa-root sh -ec '
  mkdir /guest
  cp -a /usr /boot /bin /lib /lib64 /sbin /etc /var /root /opt /home /guest/
  mkdir -p /guest/dev /guest/run /guest/proc /guest/sys /guest/tmp /guest/mnt /guest/media /guest/srv
  chmod 1777 /guest/tmp
  cp /boot/vmlinuz-* /out/kernel
  cp /boot/initrd.img-* /out/initrd
  truncate -s 4G /out/guest.img
  mkfs.ext4 -q -F -d /guest /out/guest.img
  chmod 644 /out/kernel /out/initrd
  chown '"$(id -u):$(id -g)"' /out/guest.img'
for boot in FIRST SECOND; do
  timeout 420 qemu-system-x86_64 -machine accel=kvm:tcg -m 2048 -smp 2 -nic none \
    -display none -serial stdio -no-reboot -kernel "$tmp/kernel" -initrd "$tmp/initrd" \
    -drive "file=$tmp/guest.img,format=raw,if=virtio" \
    -append 'root=/dev/vda rw console=ttyS0 quiet systemd.show_status=no' | tee "$tmp/$boot.log"
  grep -q "${boot}_BOOT_OK" "$tmp/$boot.log"
done
