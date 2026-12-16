"""Onboard a disposable real Music Assistant on a private internal bridge."""
from pathlib import Path
import subprocess
import sys
import secrets
import tarfile
import io

IMAGE = "ghcr.io/music-assistant/server@sha256:4ac0d5844363fbbefd6a61251df09d96cd546e05e01b8c1cc1a28803f0935e07"
PROBE = """
import json, secrets, tempfile, time
from pathlib import Path
from urllib.request import Request, urlopen
from native_host import request, install

base = 'http://127.0.0.1:8095'
for retry in range(90):
    try:
        info = request(base+'/info')
        if info.get('server_id'):
            break
    except (ValueError, OSError):
        pass
    time.sleep(1)
else:
    raise RuntimeError("MA startup timed out")
body = json.dumps(dict(username='Preview',password=secrets.token_hex(16),device_name='Preview QA')).encode()
with urlopen(Request(base+'/setup', data=body, headers={'Content-Type':'application/json'}), timeout=20) as r:
    token = json.load(r)['token']
if not request(base+'/info').get('onboard_done'):
    request(base+'/api', token, 'config/onboard_complete')
with tempfile.TemporaryDirectory() as work:
    root = Path(work)
    install(root, base, token, False, timezone="UTC")
    durable = json.loads((root/'config.json').read_text())['ma_token']
    assert durable and durable != token
    request(base+'/api', durable, 'music/playlists/library_items', {'limit':1})
    print('Verified MA', info['server_version'], 'onboarding and independent catalog token')
"""


def main():
    cli = ["docker", "--context", "desktop-linux"] if sys.platform == "darwin" else ["docker"]
    network = "cc-qa-" + secrets.token_hex(8)
    subprocess.run([*cli, "network", "create", "--internal", network], check=True, stdout=subprocess.DEVNULL)
    try:
        run(cli, network)
    finally:
        subprocess.run([*cli, "network", "rm", network], check=True, stdout=subprocess.DEVNULL)


def run(cli, network):
    container = subprocess.check_output([*cli, "run", "--network", network, "-d", "--rm",
                                         "--tmpfs", "/data:rw,size=512m", "--entrypoint", "sh", IMAGE,
                                         "-ec", """echo '{"core":{"discovery":{"values":{"zeroconf_interfaces":"all"}}}}' >/data/settings.json
exec mass --data-dir /data --safe-mode"""], text=True).strip()
    try:
        buf = io.BytesIO()
        with tarfile.open(fileobj=buf, mode="w") as archive:
            for module in ("native_host.py", "receiver_http.py"):
                archive.add(Path(__file__).with_name(module), arcname=module)
        subprocess.run([*cli, "cp", "-", container + ":/tmp"], input=buf.getvalue(), check=True)
        subprocess.run([*cli, "exec", "-w", "/tmp", "-i", container, "python3", "-"],
                       input=PROBE, text=True, check=True, timeout=150)
    finally:
        subprocess.run([*cli, "stop", "-t", "10", container], check=True, stdout=subprocess.DEVNULL)



if __name__ == "__main__":
    main()
