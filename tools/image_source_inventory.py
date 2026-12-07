"""Collect release-image component versions, notices and exact source locations."""
import hashlib
from importlib import metadata
import io
import json
from pathlib import Path
import platform
import subprocess
import sys
import tarfile
from urllib.parse import quote
from urllib.request import urlopen

arch, revision, repository = sys.argv[1:]
source = Path("/tmp/image-sources")
source.mkdir()
inventory = {"revision": revision,
             "application_source": f"https://github.com/{repository}/archive/{revision}.tar.gz",
             "architecture": arch, "python": platform.python_version()}

# Include the exact Python distributions, notably Mutagen, with their notices.
pypi = {}
for dist in metadata.distributions():
    name, version = dist.metadata["Name"], dist.version
    with urlopen(f"https://pypi.org/pypi/{quote(name)}/{quote(version)}/json", timeout=60) as response:
        files = json.load(response)["urls"]
    sdist = next(f for f in files if f["packagetype"] == "sdist")
    with urlopen(sdist["url"], timeout=120) as response:
        raw = response.read()
    if hashlib.sha256(raw).hexdigest() != sdist["digests"]["sha256"]:
        raise ValueError("Invalid sdist for " + name)
    (source / Path(sdist["filename"]).name).write_bytes(raw)
    pypi[name] = {"version": version, "source": sdist["url"], "sha256": sdist["digests"]["sha256"]}

inventory["python_packages"] = pypi
inventory["cpython_source"] = f"https://www.python.org/ftp/python/{platform.python_version()}/Python-{platform.python_version()}.tar.xz"
rows = subprocess.check_output(["dpkg-query", "-W", "-f",
    '${binary:Package}\t${Version}\t${source:Package}\t${source:Version}\\n'], text=True)
debian = []
for line in rows.splitlines():
    binary, version, name, src_version = line.split("\t")
    debian.append({"package": binary, "version": version,
                   "source": f"https://snapshot.debian.org/package/{quote(name)}/{quote(src_version)}/"})
inventory["debian_packages"] = debian
ffmpeg = subprocess.check_output(["ffmpeg", "-version"], text=True)
if "--enable-nonfree" in ffmpeg:
    raise ValueError("Non-redistributable FFmpeg configuration")
(source / "ffmpeg-build.txt").write_text(ffmpeg)
(source / "source-index.json").write_text(json.dumps(inventory, indent=2) + "\n")
with tarfile.open(fileobj=sys.stdout.buffer, mode="w|gz") as out:
    out.add(source, arcname="sources")
    for notice in Path("/usr/share/doc").glob("*/copyright"):
        if notice.is_file():
            data = notice.read_bytes()
            entry = tarfile.TarInfo("debian-notices/" + notice.parent.name + "/copyright")
            entry.size = len(data)
            out.addfile(entry, io.BytesIO(data))
