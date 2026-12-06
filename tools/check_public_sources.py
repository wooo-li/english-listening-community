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
    "docs/assets/user-guide/listening-history.png": "e7f4e4de2c5298c9f813610d63cb9fa1561606f0c6d9d5a307fe7e9fa044e9cc",
    "docs/assets/user-guide/en/listening-history.png": "7bdcbaa4652b365ac09630f46880f91d9de25aa6454d14ffcda382b43bacb34c",
    "docs/assets/user-guide/mobile-plans.png": "fe755955e8e2cc85321a0ebd1061998d7429a6f08456c9b329625f47061caa46",
    "docs/assets/user-guide/en/mobile-plans.png": "e991e406e390f3b5fef91c74145848d45b2b3c586e471ee2096dfac82be926cd",
    "docs/assets/user-guide/create-account.png": "0c9cb0973b02d4462606eee6304226ec642d6cb4252489a2621c686ee9f46b1d",
    "docs/assets/user-guide/en/create-account.png": "55e2355c6c8fe3755f1d55179f6c9ae8bdcc44d951bc428dddf017772229c429",
    "docs/assets/user-guide/en/browser-receiver.png": "f6bb37c2ff833451e7ab2b625008af5ce7ea55c9da8d5dc05bffa8c819d3b49d",
    "docs/assets/user-guide/en/change-speaker.png": "fff52a4d6c494552f9005024c09c3bfe85c85ccddde588784ed3c2bcf1c8676c",
    "docs/assets/user-guide/en/choose-audio.png": "e846951c55cd45038e72ce1e8ba1e9a8568bc7cb4fee64ddb6f6a28f01a7710e",
    "docs/assets/user-guide/en/library.png": "b97e1a97cb6db77434f6dd937f75bc58bd0f6c0ced14e39c350ef68466dc124f",
    "docs/assets/user-guide/en/my-plans.png": "cf32ca0a791678de0d60e088cc4cdfcfe85bb87d3245adb34b71c639a397c0fd",
    "docs/assets/user-guide/en/past-plan-detail.png": "a521b007eea3c8b292091368f47b4716bee5e42daeb3dfa4309abe28062e636a",
    "docs/assets/user-guide/en/past-plans.png": "6879617f5daeb258a89de5967f6ed214e872c947b39f8175973f0c62804444fc",
    "docs/assets/user-guide/en/playback.png": "989bd967c6e975923e15e07031aeec0d80d9ad7c9442056a3cd4848d52ef8000",
    "docs/assets/user-guide/en/playlist-editor.png": "18885f56f508b08324dff6ad2386f31aa199bf57b27883a43888f0b53fcb066d",
    "docs/assets/user-guide/en/sign-in.png": "2fab17bb88806062c54264eea05b02dd914754333264ad25b261f3d276bc0af9",
    "docs/assets/user-guide/en/voice-prompts.png": "65c7c8eef9cb0d7c08bee0dd95b26f13c0df470243d765710145d63ef9b22469",
    "docs/assets/user-guide/en/weekly-schedule.png": "f543a8cff8444dc37fa53d2c162f4fa54861a5482d6682f7c42a5abc59d8d760",
    "docs/assets/user-guide/browser-receiver.png": "349ed02d9733b4872210e3cd7d71ba168d0a361fdd561ffa630d38c2894a2f89",
    "docs/assets/user-guide/change-speaker.png": "71c8b43ecd8d87fefdeba691f8602b6e12444142feaf71f7f9757296b608ce81",
    "docs/assets/user-guide/choose-audio.png": "bf0260e417ebd756ccf851250547d19bff8e5d5e4bd1f07291a71c4b8cb394d7",
    "docs/assets/user-guide/library.png": "5d75995225206371d46ed7cc2e22a32cad2c7571cdd0794c74bd409bd4716ecc",
    "docs/assets/user-guide/my-plans.png": "e9e39604ff594cd17f9fb007b2a83cf92ede31add809093833f84adfec06c3f1",
    "docs/assets/user-guide/past-plan-detail.png": "c99764605dfcfe748bf4c52de4532ac81325f2d85ea17cae611e4c93d08a2828",
    "docs/assets/user-guide/past-plans.png": "1d7a7ffeba50e9b3f113fbc97ecfa76fe6229aff50de03062e24ff8f159cd4d4",
    "docs/assets/user-guide/playback.png": "92e4cacddc43a8fa7f2ae542d1734b71a4befb5e0954fb6dfcbb746a50625ef2",
    "docs/assets/user-guide/playlist-editor.png": "4021053977380164374e5035459febd96bc7fbc2cc6a4b857ad7206eed53dca6",
    "docs/assets/user-guide/sign-in.png": "79a1f8cb16a1f00be58e488e9f3ef1b9706f0099b3861618fb8a051d48004230",
    "docs/assets/user-guide/voice-prompts.png": "3c66af2f463777f722a13c9dafd18e649950d182b11661ac31d54cf9125db82d",
    "docs/assets/user-guide/weekly-schedule.png": "7d4d6992e7cb301f45390fbaaeb9475da3b21397cd160e75693e52187d38ab23",
    "docs/design/assets/browser-receiver-offline.png": "f0e34eaf47a3e3e485cf40da6e71952316f78748695fa06bb70c15f466aa8291",
    "docs/design/assets/browser-receiver-edit.png": "855a6ff91f0035edc4f9595f4802de1a4a0b126f51acc4aa77e8fe14fc0e0552",
}

# Original app-icon exports from the reviewed in-repo SVG; never arbitrary uploads.
REVIEWED_APP_ICONS = {
    "listening/static/icons/apple-touch-icon.png": "b48f82e7783e59966dd69c8c22d29294c540684aa40f86e5d0f4af43519e11d3",
    "listening/static/icons/favicon-16.png": "32703b1d2606126cfb5785359130b129206aa0320e6ef5e65ab8f3d71b48081c",
    "listening/static/icons/favicon-32.png": "90375dca7c7bb8264ab0ca695e92669dc30347a7985f5aa4c23bf11bd70d517c",
    "listening/static/icons/icon-192.png": "60dbdd2716840c6bdf639d93da4266831242ea578d43a4c10c26db7f8933921c",
    "listening/static/icons/icon-512.png": "b8a293cab549490e9c24934d8458a1faab88a61b10924e4a5acf0ef9152d4ca0",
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
