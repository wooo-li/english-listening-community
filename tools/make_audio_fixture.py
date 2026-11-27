#!/usr/bin/env python3
"""Create three distinct, generated WAV tones for playback verification."""
from __future__ import annotations
import argparse
import array
import hashlib
import json
import math
from pathlib import Path
import sys
import wave


def create_fixture(output: Path, seconds: float = 10.0, *, overwrite: bool = False):
    if not math.isfinite(seconds) or not 1 <= seconds <= 60:
        raise ValueError("Choose a duration between 1 and 60 seconds.")
    rate = 44100
    frames = round(seconds * rate)
    names = [("A", 440), ("B", 554), ("C", 659)]
    targets = [output / (name + ".wav") for name, _ in names] + [output / "manifest.json"]
    if any(path.exists() for path in targets) and not overwrite:
        raise ValueError("Fixture files already exist; choose a new directory or pass --overwrite.")
    if any(path.is_symlink() or (path.exists() and not path.is_file()) for path in targets):
        raise ValueError("Fixture output paths must be regular files, not symlinks.")
    output.mkdir(parents=True, exist_ok=True)
    manifest = {"generated": True, "source": "Mathematically generated sine tones; no third-party recordings.",
                "sample_rate": rate, "channels": 1, "sample_width_bytes": 2, "tracks": []}
    for name, frequency in names:
        samples = array.array("h")
        fade = max(1, round(.03 * rate))
        for index in range(frames):
            envelope = min(1.0, index / fade, (frames - 1 - index) / fade)
            samples.append(round(5000 * envelope * math.sin(2 * math.pi * frequency * index / rate)))
        if sys.byteorder != "little":
            samples.byteswap()
        target = output / (name + ".wav")
        with wave.open(str(target), "wb") as audio:
            audio.setnchannels(1); audio.setsampwidth(2); audio.setframerate(rate)
            audio.writeframes(samples.tobytes())
        manifest["tracks"].append({"name": name, "filename": target.name,
            "duration_seconds": frames / rate, "frequency_hz": frequency,
            "sha256": hashlib.sha256(target.read_bytes()).hexdigest()})
    (output / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    return manifest


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--seconds", type=float, default=10)
    parser.add_argument("--overwrite", action="store_true")
    args = parser.parse_args(argv)
    try:
        result = create_fixture(args.output, args.seconds, overwrite=args.overwrite)
    except (ValueError, OSError) as error:
        parser.error(str(error))
    print(json.dumps({"output": str(args.output), "tracks": len(result["tracks"]),
                      "seconds_per_track": result["tracks"][0]["duration_seconds"]}, indent=2))
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
