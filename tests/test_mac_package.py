import contextlib
import io
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
import subprocess

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import mac_package_runtime as runtime


class PackageTests(unittest.TestCase):
    def test_image_import_then_reopen(self):
        with TemporaryDirectory() as tmp:
            resources = Path(tmp)
            image = {"id": "sha256:123", "tag": "english-listening/mac:2.1-test"}
            (resources / "image.json").write_text(json.dumps(image))
            state = {}
            operations = []
            def docker(args, **kwargs):
                op = args[4]
                operations.append(op)
                if op == "load":
                    state[image["id"]] = image["id"]
                elif op == "tag":
                    state[args[-1]] = state[args[-2]]
                if op == "inspect" and args[-1] not in state:
                    return subprocess.CompletedProcess(args, 1, "")
                return subprocess.CompletedProcess(args, 0, state.get(args[-1], ""))
            with patch.object(subprocess, "run", side_effect=docker):
                for _ in range(2):
                    self.assertEqual(runtime.ensure_image(resources, io.StringIO()), image["tag"])
            self.assertEqual(operations, ["inspect", "load", "inspect", "tag", "inspect"])

    def test_missing_desktop_then_retry(self):
        with contextlib.ExitStack() as stack:
            stack.enter_context(patch.dict(runtime.os.environ))
            stack.enter_context(patch.object(runtime, "docker_ready", side_effect=[False, False, True]))
            stack.enter_context(patch.object(Path, "is_dir", return_value=False))
            run = stack.enter_context(patch.object(subprocess, "run", return_value=subprocess.CompletedProcess([], 0, '("zh-Hans")')))
            prompt = stack.enter_context(patch.object(runtime, "prompt", side_effect=["下载 Docker", "重新检查"]))
            runtime.prepare_docker()
            self.assertEqual(prompt.call_count, 2)
            run.assert_called_with(["/usr/bin/open", runtime.DOCKER_HELP], check=True)

    def test_installed_desktop_starts(self):
        with contextlib.ExitStack() as stack:
            stack.enter_context(patch.dict(runtime.os.environ))
            stack.enter_context(patch.object(runtime, "docker_ready", side_effect=[False, True]))
            stack.enter_context(patch.object(Path, "is_dir", return_value=True))
            run = stack.enter_context(patch.object(subprocess, "run", return_value=subprocess.CompletedProcess([], 0, '("en")')))
            runtime.prepare_docker()
            run.assert_called_with(["/usr/bin/open", "-g", "-a", "/Applications/Docker.app"], capture_output=True)
