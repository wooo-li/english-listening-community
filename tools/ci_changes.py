"""Select CI suites for GitHub push and pull request events using local Git history."""
import json
import os
import subprocess
from fnmatch import fnmatchcase
from pathlib import Path

SUITES = {"python", "container", "ui", "windows"}


def suites_for(path):
    if path in {".github/actions/setup-age/action.yml",
                ".github/workflows/ci.yml", "tools/ci_changes.py", ".github/workflows/release-v5.yml",
                ".github/workflows/promote-images-v5.yml", "tools/promote_images_v5.py",
                ".github/workflows/native-preview.yml", "tools/release_pipeline_v5.py", "tools/release_v5.py",
                "tools/rehearse_v5.py", "tools/check_release_v5.py", "tools/release_gate_v5.py",
                "tools/sign_native_feed.py", "tools/release-v5.json", "tools/build_release_kits.py"}:
        return SUITES
    if (path.endswith((".md", ".rst")) or path.startswith(("docs/", "site/", "design/prototypes/", ".github/ISSUE_TEMPLATE/"))
            or (path.startswith("validation/") and not path.endswith(".py"))):
        return set()
    if path in {"tests/test_native_windows.py", "tools/native-windows/Setup.iss",
                "tools/native-windows/Service.cs", "tests/test_windows_shutdown.ps1",
                "tools/installer_icons.py", "tools/build_receiver_installer.py", "tools/desktop_receiver_installer.py", "tools/desktop_receiver.py",
                "tools/mac_receiver_wizard.py", "tools/mac_speaker_family.py", "tools/bind_host_speaker.py",
                "tools/receiver_login.py", "tools/receiver_process.py", "tools/receiver_http.py",
                "tools/host_output_probe.py"}:
        return {"python", "windows"}
    if path.startswith("tools/windows-wizard/") or path in {".github/workflows/release-image.yml", "listening/first_run.py", "listening/host_speaker.py",
            "tools/compose_update_worker.py", "tools/pre_upgrade.py", "listening/__init__.py", "listening/Music-Assistant.compose.yaml", "LICENSE", "NOTICE", "COPYING"}:
        return {"python", "windows", "container"}
    if path in {"tools/nas_update_service.py", "tools/linux-wizard/build.py"}:
        return {"python", "container"}
    if path.startswith("tests/ui/") or path in {"package.json", "package-lock.json", "playwright.config.js"}:
        return {"ui"}
    if path.startswith(("listening/static/", "home-assistant/www/", "tools/receiver-build/")):
        # Python also verifies the UI assets and receiver build recipe in packaged artifacts.
        return SUITES
    if (path.startswith(("listening/", "cuckoocue/")) or path in {"requirements.txt", "tools/check_distribution.py",
                                                  "LICENSE", "COPYING", "NOTICE"}):
        return {"python", "container"}
    if path in {".dockerignore", "Dockerfile", "Dockerfile.nas"}:
        return {"container"}
    if fnmatchcase(path, "compose*.yaml") or path.startswith("deploy/"):
        return {"python", "container"}
    if path.startswith(("tests/", "tools/", "home-assistant/", "validation/manual/")) or path in {
        "MANIFEST.in", "pyproject.toml", ".env.example", "Install on Mac.command",
    } or fnmatchcase(path, "app-config*.json"):
        return {"python"}
    if path.startswith(".github/") or path == ".gitignore":
        return set()
    return SUITES  # Unclassified new source should receive coverage.


def select(event_name, event):
    if event_name == "pull_request":
        pr = event["pull_request"]
        revisions = [pr["base"]["sha"] + "..." + pr["head"]["sha"]]
    elif event_name == "push" and event["ref"].startswith("refs/heads/"):
        head, base = event["after"], event["before"]
        if base == "0" * 40:
            # On a new branch use its divergence from the default branch when available.
            base = "refs/remotes/origin/" + event["repository"]["default_branch"]
            if event["ref"] == "refs/heads/" + event["repository"]["default_branch"]:
                return SUITES
            revisions = [base + "..." + head]
        else:
            revisions = [base, head]
    else:
        return SUITES  # Manual full verification or release tag.
    diff = subprocess.run(["git", "diff", "--name-only", "--no-renames", "-z", *revisions, "--"],
                          stdout=subprocess.PIPE)
    if diff.returncode:
        return SUITES  # The old tip can be unreachable after a force push.
    changed = set()
    for raw_path in diff.stdout.split(b"\0"):
        if raw_path:
            changed.update(suites_for(os.fsdecode(raw_path)))
    return changed


if __name__ == "__main__":
    enabled = select(os.environ["GITHUB_EVENT_NAME"], json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text()))
    with Path(os.environ["GITHUB_OUTPUT"]).open("a") as output:
        for suite in sorted(SUITES):
            print(f"{suite}={str(suite in enabled).lower()}", file=output)
