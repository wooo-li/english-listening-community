import unittest
from unittest.mock import patch
from subprocess import CompletedProcess

from tools.ci_changes import SUITES, select, suites_for


class CiChangesTests(unittest.TestCase):
    def test_paths_select_consumers(self):
        for path, expected in {
            "site/index.html": set(), "site/zh/index.html": set(), "site/style.css": set(),
            "site/sitemap.xml": set(), "README.zh-CN.md": set(), "docs/mac-family-trial.zh-CN.html": set(),
            ".github/ISSUE_TEMPLATE/bug_report.yml": set(),
            "tools/installer_icons.py": {"python", "windows"},
            "tools/native-windows/Service.cs": {"python", "windows"},
            "tools/native-windows/Setup.iss": {"python", "windows"},
            "tests/test_native_windows.py": {"python", "windows"},
            "tests/test_windows_shutdown.ps1": {"python", "windows"},
            "tests/ui/fixture.html": {"ui"}, "tests/test_engine.py": {"python"},
            "cuckoocue/listening/schedule.py": {"python", "container"},
            "Dockerfile": {"container"}, "listening/engine.py": {"python", "container"},
            "listening/static/control.html": SUITES, "tools/ci_changes.py": SUITES,
            ".github/actions/setup-age/action.yml": SUITES,
            ".github/workflows/ci.yml": SUITES, ".github/workflows/release-v5.yml": SUITES,
            ".github/workflows/promote-images-v5.yml": SUITES, "tools/promote_images_v5.py": SUITES,
            "tools/release_pipeline_v5.py": SUITES, "tools/rehearse_v5.py": SUITES,
        }.items():
            with self.subTest(path=path):
                self.assertEqual(suites_for(path), expected)

    @patch("tools.ci_changes.subprocess.run")
    def test_pull_request_includes_all_changes_and_both_sides_of_renames(self, diff):
        diff.return_value = CompletedProcess([], 0, b"site/zh/index.html\0docs/renamed.md\0tests/ui/removed.spec.js\0")
        event = {"pull_request": {"base": {"sha": "base"}, "head": {"sha": "head"}}}
        self.assertEqual(select("pull_request", event), {"ui"})
        self.assertIn("base...head", diff.call_args.args[0])
        self.assertIn("--no-renames", diff.call_args.args[0])

    @patch("tools.ci_changes.subprocess.run")
    def test_docs_push_and_missing_base(self, diff):
        event = {"ref": "refs/heads/main", "before": "before", "after": "after"}
        diff.return_value = CompletedProcess([], 0, b"docs/USER_GUIDE.md\0site/index.html\0site/zh/index.html\0")
        self.assertEqual(select("push", event), set())
        self.assertEqual(diff.call_args.args[0][-3:], ["before", "after", "--"])
        diff.return_value = CompletedProcess([], 1, b"")
        self.assertEqual(select("push", event), SUITES)

    def test_manual_and_tag(self):
        self.assertEqual(select("workflow_dispatch", {}), SUITES)
        self.assertEqual(select("push", {"ref": "refs/tags/v2.1"}), SUITES)
