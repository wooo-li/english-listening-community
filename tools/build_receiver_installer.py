"""Build offline desktop receiver installers from checksum-pinned upstream assets."""
import argparse
import hashlib
import io
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
import tarfile
import tempfile
from urllib.request import urlopen
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from desktop_receiver import ASSETS, VERSION, asset_name
from listening import __version__

PYTHON = "python-3.14.8-embed-amd64.zip"
PYTHON_SHA = "a93abe456ab01bd96d7a085b3cdb6566b3063f4241360d114142fbdb07f0a310"
MODULES = ("desktop_receiver_installer", "desktop_receiver", "receiver_http", "mac_receiver_wizard",
           "mac_speaker_family", "bind_host_speaker", "receiver_login", "receiver_process", "host_output_probe")


def asset(cache, url, digest):
    path = cache / url.rsplit("/", 1)[-1]
    if not path.is_file():
        with tempfile.NamedTemporaryFile(dir=cache, delete=False) as tmp:
            download = Path(tmp.name)
        try:
            with urlopen(url, timeout=90) as response, download.open("wb") as out:
                shutil.copyfileobj(response, out)
            if hashlib.sha256(download.read_bytes()).hexdigest() != digest:
                raise ValueError("Invalid download: " + path.name)
            download.replace(path)
        finally:
            download.unlink(missing_ok=True)
    if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
        raise ValueError("Invalid cached asset: " + path.name)
    return path


def payload(app, archive):
    app.mkdir(parents=True)
    for name in MODULES:
        shutil.copy2(ROOT / "tools" / (name + ".py"), app)
    (app / "listening").mkdir()
    for name in ("__init__.py", "host_speaker.py"):
        shutil.copy2(ROOT / "listening" / name, app / "listening")
    for name in ("LICENSE", "COPYING", "NOTICE", "THIRD_PARTY_NOTICES.md"):
        shutil.copy2(ROOT / name, app)
    shutil.copy2(archive, app)


def deb_member(folder):
    buffer = io.BytesIO()
    def package_metadata(info):
        info.uid = info.gid = 0
        info.uname = info.gname = "root"
        # The desktop entry invokes python3. All packaged files are public data,
        # independent of the builder's umask and private download cache.
        info.mode = 0o755 if info.isdir() else 0o644
        return info
    # dpkg rejects the PAX headers Python emits for fractional timestamps.
    with tarfile.open(fileobj=buffer, mode="w:gz", format=tarfile.USTAR_FORMAT) as tar:
        for child in sorted(folder.iterdir()):
            tar.add(child, arcname="./" + child.name, filter=package_metadata)
    return buffer.getvalue()


def deb(path, control, data):
    with path.open("wb") as out:
        out.write(b"!<arch>\n")
        for name, body in (("debian-binary", b"2.0\n"), ("control.tar.gz", deb_member(control)),
                           ("data.tar.gz", deb_member(data))):
            out.write(f"{name:<16}{0:<12}{0:<6}{0:<6}{'100644':<8}{len(body):<10}`\n".encode())
            out.write(body)
            if len(body) % 2:
                out.write(b"\n")


def build(target, cache, dest, compiler=None, framework_refs=None):
    url = "https://github.com/Sendspin/sendspin-cpp-cli/releases/download/v" + VERSION + "/" + asset_name(target)
    archive = asset(cache, url, ASSETS[target])
    with tempfile.TemporaryDirectory() as tmp:
        staging = Path(tmp)
        if target.startswith("windows"):
            app = staging / "app"
            payload(app, archive)
            runtime_zip = asset(cache, "https://www.python.org/ftp/python/3.14.8/" + PYTHON, PYTHON_SHA)
            runtime = staging / "runtime"
            with zipfile.ZipFile(runtime_zip) as z:
                z.extractall(runtime)
            with (runtime / "python314._pth").open("a") as paths:
                paths.write("\n../app\n")
            filename = dest.resolve() / f"CuckooCue-Speaker-Setup-{__version__}-Windows-x64.exe"
            bundle = staging / "speaker.zip"
            with zipfile.ZipFile(bundle, "w", zipfile.ZIP_DEFLATED) as z:
                for directory in (app, runtime):
                    for f in sorted(directory.rglob("*")):
                        if f.is_file():
                            z.write(f, f.relative_to(staging).as_posix())
            metadata = staging / "Version.cs"
            metadata.write_text(f'[assembly: System.Reflection.AssemblyVersion("{__version__}.0")]\n'
                                '[assembly: System.Reflection.AssemblyProduct("CuckooCue Speaker")]\n',
                                encoding="utf-8")
            compiler = compiler or shutil.which("csc")
            if not compiler:
                raise RuntimeError("Building the speaker EXE requires the .NET Framework C# compiler (csc).")
            refs = ["System.Windows.Forms", "System.IO.Compression", "System.IO.Compression.FileSystem"]
            flags = []
            if framework_refs:
                flags = ["-noconfig", "-nostdlib+"]
                refs.extend(["mscorlib", "System", "System.Core"])
            ref_dir = framework_refs.resolve() if framework_refs else Path()
            png = (ROOT / "listening/static/icons/icon-192.png").read_bytes()
            icon = staging / "speaker.ico"
            icon.write_bytes(struct.pack("<HHHBBBBHHII", 0, 1, 1, 192, 192, 0, 0, 1, 32, len(png), 22) + png)
            subprocess.run([compiler, *flags, "-nologo", "-target:winexe", "-platform:x64", "-optimize+",
                            "-win32manifest:" + str(ROOT / "tools/windows-wizard/app.manifest"),
                            "-win32icon:" + str(icon),
                            *["-r:" + str(ref_dir / (name + ".dll")) for name in refs],
                            "-resource:speaker.zip,speaker.zip", "-out:" + str(filename), str(metadata),
                            str(ROOT / "tools/windows-wizard/SpeakerSetup.cs")], cwd=staging, check=True)
        else:
            data = staging / "data"
            app = data / "usr/share/english-listening-receiver"
            payload(app, archive)
            apps = data / "usr/share/applications"
            apps.mkdir()
            (apps / "english-listening-receiver.desktop").write_text(
                "[Desktop Entry]\nType=Application\nName=CuckooCue Speaker\nName[zh_CN]=布谷铃扬声器\n"
                "Exec=/usr/bin/python3 /usr/share/english-listening-receiver/desktop_receiver_installer.py\n"
                "Icon=audio-speakers\nTerminal=false\nCategories=AudioVideo;Audio;\n", encoding="utf-8")
            control = staging / "control"
            control.mkdir()
            arch = "amd64" if target.endswith("x86_64") else "arm64"
            with tarfile.open(archive) as tar:
                binary = next(m for m in tar if m.name.endswith("/bin/sendspin-cli"))
                versions = re.findall(rb'GLIBC_(\d+)\.(\d+)\x00', tar.extractfile(binary).read())
            floor = ".".join(map(str, max((int(a), int(b)) for a,b in versions)))
            (control / "control").write_text(
                f"Package: english-listening-receiver\nVersion: {__version__}\nArchitecture: {arch}\n"
                "Maintainer: English Listening contributors\nSection: sound\nPriority: optional\n"
                f"Depends: python3 (>= 3.9), systemd, libpam-systemd, libc6 (>= {floor}), libstdc++6, libgcc-s1, "
                "libavahi-compat-libdnssd1, libasound2t64 | libasound2, libportaudio2, libpulse0, "
                "libpipewire-0.3-0t64 | libpipewire-0.3-0\nRecommends: avahi-utils, xdg-utils\n"
                "Description: Set up this desktop as a speaker for a household Music Assistant\n")
            filename = dest / f"english-listening-receiver_{__version__}_{arch}.deb"
            deb(filename, control, data)
    return filename


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("target", choices=ASSETS)
    parser.add_argument("--cache", type=Path, default=ROOT / ".build-cache/receiver")
    parser.add_argument("--output", type=Path, default=ROOT / "dist/receiver")
    parser.add_argument("--compiler", help="Path to the .NET Framework C# compiler (csc)")
    parser.add_argument("--framework-refs", type=Path, help=".NET Framework 4.8 reference assemblies")
    args = parser.parse_args()
    for directory in (args.cache, args.output):
        directory.mkdir(parents=True, exist_ok=True)
    print(build(args.target, args.cache, args.output, args.compiler, args.framework_refs))
