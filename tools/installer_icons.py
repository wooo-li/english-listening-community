"""Package the existing CuckooCue artwork for the operating system launchers."""
from pathlib import Path
import struct
import subprocess

ICONS = Path(__file__).resolve().parents[1] / "listening/static/icons"


def mac_icon(work, destination):
    iconset = work / "CuckooCue.iconset"
    iconset.mkdir()
    for size in (16, 32, 128, 256, 512):
        for factor, suffix in ((1, ""), (2, "@2x")):
            pixels = str(size * factor)
            subprocess.run(["/usr/bin/sips", "-z", pixels, pixels, str(ICONS / "icon-512.png"),
                            "--out", str(iconset / f"icon_{size}x{size}{suffix}.png")],
                           stdout=subprocess.DEVNULL, check=True)
    subprocess.run(["/usr/bin/iconutil", "-c", "icns", str(iconset), "-o", str(destination)], check=True)


def windows_icon(destination):
    # ICO can contain PNG frames directly. Keep a small frame for Start and taskbar icons.
    frames = [(16, "favicon-16.png"), (32, "favicon-32.png"), (192, "icon-192.png")]
    header = bytearray(struct.pack("<HHH", 0, 1, len(frames)))
    data = bytearray()
    for size, name in frames:
        png = (ICONS / name).read_bytes()
        offset = 6 + 16 * len(frames) + len(data)
        header.extend(struct.pack("<BBBBHHII", size, size, 0, 0, 1, 32, len(png), offset))
        data.extend(png)
    destination.write_bytes(header + data)
