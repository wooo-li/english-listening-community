"""Check public source files and local documentation links without network access."""
from __future__ import annotations

import argparse
import ast
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
from urllib.parse import unquote, urlsplit


ROOT = Path(__file__).resolve().parents[1]
SKIP = {".git", ".venv", "venv", "node_modules", "__pycache__", "backups", "releases",
        "data", "audio", "local", "reports", "generated", "dist", "build", ".build-cache",
        "playwright-report", "test-results", "test-media", ".cache", ".pytest_cache"}
PRIVATE_FILES = {".env", "app-config.json", "credentials.json", ".session.json", "secrets.yaml"}
PATTERNS = {
    "personal home directory": re.compile("/" + "Users" + r"/[^\s<>`]+"),
    "private network address": re.compile(r"(?<![\w.])192\.168\.\d{1,3}\.\d{1,3}(?![\w.])"),
    "private key": re.compile(r"-----BEGIN (?:[A-Z ]* )?PRIVATE KEY-----"),
    "GitHub credential": re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{30,})\b"),
}


# Documentation images use example data and were visually reviewed for publication.
# Pin exact bytes so replacing an image requires a fresh privacy/content review.
REVIEWED_DOC_IMAGES = {
    "docs/assets/user-guide/listening-history.png": "9e07bc5e4245ab09eec4b46040427394df3dea81d972f45e551704235cd49892",
    "docs/assets/user-guide/en/listening-history.png": "65defc6b77a0195b275ed89d38093880ff295b59cd56eb7b6d724440fdddfca5",
    "docs/assets/user-guide/mobile-plans.png": "7fc588f6f72749903135693c184f6dd2ac23dd74418657f1c2e8dd62b6f4813f",
    "docs/assets/user-guide/en/mobile-plans.png": "c58861119bef33f6a63601266000fc9db1a0e3b90e15929b719952cc27e5ae21",
    "docs/assets/user-guide/create-account.png": "c954b544fbfb7076418708bb55fa2ca60c5b348305a6d29e7a714d7f7392914d",
    "docs/assets/user-guide/en/create-account.png": "669a5f458edae2b34320ab5f6e58c974fbc9c85df8e0cefc525ef771dd7f9122",
    "docs/assets/user-guide/en/browser-receiver.png": "f6bb37c2ff833451e7ab2b625008af5ce7ea55c9da8d5dc05bffa8c819d3b49d",
    "docs/assets/user-guide/en/change-speaker.png": "da53fed52303e5339415ff590cf466d84b2661a498caab5400e96ae19219ec96",
    "docs/assets/user-guide/en/choose-audio.png": "f533bccddc3a5e3b43d014b434667900daf7794a1948b14dcc5f7f4543c9b95c",
    "docs/assets/user-guide/en/my-plans.png": "ba37516b424b925d0b059cefe8e3376a3fc6d1c82180416eef7580b4b07bde0b",
    "docs/assets/user-guide/en/playback.png": "e7171e23ab0f848523820fcf9290885c7f60a324d283098d08fdffecee41b678",
    "docs/assets/user-guide/en/playlist-editor.png": "24b7fe0553a0c681f868358e565fddf242ea9aa55cbca9b5addd7102c13990b9",
    "docs/assets/user-guide/en/voice-prompts.png": "67d815f0ab9715b5f825ffdec787ba1d4a4a4cb7c1ac42a39cb982bf9f95716d",
    "docs/assets/user-guide/en/weekly-schedule.png": "5012ec188c1a987c7339d09ace89f6fa0c4a1c779a0f2c517335f3b66b6bf5af",
    "docs/assets/user-guide/browser-receiver.png": "349ed02d9733b4872210e3cd7d71ba168d0a361fdd561ffa630d38c2894a2f89",
    "docs/assets/user-guide/change-speaker.png": "1775d5185d6d67296d477cc5205ab249609cf45a73550e1012b842c9857337d8",
    "docs/assets/user-guide/choose-audio.png": "b4847bb6fb495c10363306a3a84248a16802b088c77bf47cd02326f20e4470c7",
    "docs/assets/user-guide/my-plans.png": "963472e52b3e4d3f0265d65e33612d208472c23130f71b546648b9c8be9486a7",
    "docs/assets/user-guide/playback.png": "0db6b5cee4c858e557aefbc4ebb17eb120635f4cbf407214d24e1a83eae20dd4",
    "docs/assets/user-guide/playlist-editor.png": "11cc569de143c600aad23c205fb4e4aea84ef7c49ad630dc11986285acde6fd5",
    "docs/assets/user-guide/voice-prompts.png": "7cbb4193a47125634eec986376753d1b39d747baba661143f36489c54b89f556",
    "docs/assets/user-guide/weekly-schedule.png": "bc62acbe6dd1f8ac70ee830a805784b0f9bcebd698bef32a2cede1f235e35109",
    "docs/design/assets/browser-receiver-offline.png": "f0e34eaf47a3e3e485cf40da6e71952316f78748695fa06bb70c15f466aa8291",
    "docs/design/assets/browser-receiver-edit.png": "855a6ff91f0035edc4f9595f4802de1a4a0b126f51acc4aa77e8fe14fc0e0552",
}

# Original app-icon exports from the reviewed in-repo SVG; never arbitrary uploads.
REVIEWED_APP_ICONS = {
    "listening/static/icons/apple-touch-icon.png": "8bee7eaa0cdd9521db530bb2b0c2703428835a1791aeb2cb8999ca2677701dc4",
    "listening/static/icons/favicon-16.png": "96ab45095fb6f41bdb106af7dad106c17fb0ab77a148afc3c21ce3c285b47d62",
    "listening/static/icons/favicon-32.png": "875447ca15113ae3dcd211f169aacf36edb73eb6bf22d2c7da0c0c488b79824c",
    "listening/static/icons/icon-192.png": "e9005803dd15f41f9be32308b97febb987d8f429e6648519450e6164378eb2cc",
    "listening/static/icons/icon-512.png": "5a7c5c1c51592e706b251efe63eeb343456da10a442d459a994290addab797e3",
}


# Generated from the six fixed application prompts, with no user recordings.
REVIEWED_ANNOUNCEMENTS = {
    "listening/static/announcements/en-complete.mp3": "c5ccda37e9aeb1659b69794310b48c11b52249432beed494787ad7ecd9f7b0d3",
    "listening/static/announcements/en-end.mp3": "73fb06f8de3ecbb578b8ac69bd8085a5efe3680f631f81ce6306485aae481911",
    "listening/static/announcements/en-start.mp3": "46da19e7608f44e242999a8585050af3899d1281b2504473ff1c6eb4260c462a",
    "listening/static/announcements/zh-complete.mp3": "1b11245295da59a8d338cdf45d175eff1968dab80c522ad4ea61c870f4c3f474",
    "listening/static/announcements/zh-end.mp3": "67f21aa2b6c302781761d007c71f801dee3ff4a625deb0a4f1faa98e98497cc4",
    "listening/static/announcements/zh-start.mp3": "7b1e98306aec31b95a79955d0cb1c20a97a1ceeb7b3a49b70c0c7489610199d2",
}

REVIEWED_HANDOUTS = {
    "docs/mac-family-trial.zh-CN.pdf": "3b8418fc022750a655132679af90f66755a143bb547dde331db4e95f00821cd7",
    "docs/mac-family-trial.en.pdf": "1d6cb228622bdfff9988b2dacf38d8635b4420cfc0e3a21d3aa1640cf6e447e9",
}


def source_files():
    result = subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, capture_output=True)
    if result.returncode == 0:
        return [ROOT / item.decode() for item in result.stdout.split(b"\0") if item]
    files = []
    for directory, dirs, names in os.walk(ROOT):
        dirs[:] = [name for name in dirs if name not in SKIP and not name.endswith(".egg-info")]
        files.extend(Path(directory) / name for name in names)
    return files


def check():
    files = source_files()
    known = {path.resolve() for path in files}
    failures = []
    links = 0
    reviewed_images = REVIEWED_DOC_IMAGES | REVIEWED_APP_ICONS
    for path in files:
        name = str(path.relative_to(ROOT))
        if path.name in PRIVATE_FILES or path.name.startswith(".session"):
            failures.append(name + ": private runtime file is in the source manifest")
            continue
        # Reviewed family handout, generated from the adjacent HTML guide.
        if name in REVIEWED_HANDOUTS:
            if hashlib.sha256(path.read_bytes()).hexdigest() != REVIEWED_HANDOUTS[name]:
                failures.append(name + ": revised PDF needs privacy/content review")
            continue
        if name in REVIEWED_ANNOUNCEMENTS:
            if hashlib.sha256(path.read_bytes()).hexdigest() != REVIEWED_ANNOUNCEMENTS[name]:
                failures.append(name + ": revised voice prompt needs review")
            continue
        if name in reviewed_images:
            data = path.read_bytes()
            if not data.startswith(b"\x89PNG\r\n\x1a\n") or hashlib.sha256(data).hexdigest() != reviewed_images[name]:
                failures.append(name + ": reviewed image changed; privacy/content review required")
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            failures.append(name + ": unexpected binary file in public sources")
            continue
        for label, expression in PATTERNS.items():
            if expression.search(text):
                # Never print the matching value: a scanner report must itself
                # be safe to attach to a public issue or CI log.
                failures.append(name + ": " + label)
        if path.suffix == ".json":
            try:
                json.loads(text)
            except ValueError:
                failures.append(name + ": invalid JSON")
        if path.suffix == ".py":
            try:
                ast.parse(text, filename=name)
            except SyntaxError:
                failures.append(name + ": invalid Python syntax")
        if path.suffix != ".md":
            continue
        for raw in re.findall(r"\[[^\]]*\]\(([^)]+)\)", text):
            target = raw.strip().split(' "', 1)[0].strip("<>")
            if not target or target.startswith("#") or urlsplit(target).scheme:
                continue
            local = unquote(target.split("#", 1)[0])
            resolved = (path.parent / local).resolve()
            links += 1
            if resolved not in known and not (resolved.is_dir() and any(resolved in item.parents for item in known)):
                failures.append(name + ": local link is missing from public sources: " + local)
    return {"pass": not failures, "files_checked": len(files), "local_links_checked": links,
            "failures": failures}


def main():
    argparse.ArgumentParser(description=__doc__).parse_args()
    result = check()
    print(json.dumps(result, indent=2))
    return 0 if result["pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
