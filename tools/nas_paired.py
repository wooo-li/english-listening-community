"""Fixed NAS supervisor. Only the active worker has an online update loop."""
import os
from pathlib import Path
import select
import subprocess
import sys

from compose_update_worker import SERVICE, Worker, atomic_write, command
from cuckoocue import paired_feed as feed, paired_launcher as launcher
from nas_paired_worker import ledger

BUILTIN = Path(__file__).with_name("worker.pyz")


class Host(Worker):
    def __init__(self, root):
        super().__init__(root)
        self.selection = ledger(root)

    def files(self, pair):
        return dict(program=feed.program(self.root, pair), image=feed.image(pair))

    def job(self):
        job = self.exchange()
        if job and job["phase"] == "switching" and not job.get("committed"):
            job = self.report(job, "failed")
        return job

    def help(self, job_id):
        self.exchange(dict(id=job_id, phase="needs_help"))

    def stop(self, child):
        if child.poll() is None:
            child.terminate()
            try:
                child.wait(timeout=10)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()
        child.stdout.close()
        child.stdin.close()

    def spawn(self, program, version):
        child = subprocess.Popen([sys.executable, "-I", str(program), str(self.root)],
                                 stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        try:
            if not select.select([child.stdout], [], [], 25)[0] or child.stdout.readline() != f"ready {version}\n":
                raise RuntimeError("Updater not ready")
            return child
        except BaseException:
            self.stop(child)
            raise

    def start(self, pair, program):
        ref = feed.image(pair)
        state = self.selection.status()
        allowed = {feed.image(p) for p in (state["active"], state["candidate"]) if p}
        before = self.compose("config", "--images", SERVICE)
        if before not in allowed or self.env.read_text().strip() != "EL_IMAGE="+before:
            raise ValueError("Image pin changed outside the launcher")
        image_id = command("docker", "image", "inspect", "-f", "{{.Id}}", ref)
        if before != ref:
            self.compose("stop", "--timeout", "25", SERVICE, timeout=45)
            atomic_write(self.env, f"EL_IMAGE={ref}\n".encode())
        self.replace_service()
        current = self.compose("ps", "-q", SERVICE)
        if (not current or not self.healthy(pair.version)
                or command("docker", "inspect", "-f", "{{.Image}}", current) != image_id):
            raise RuntimeError("Server not ready or wrong image")
        return self.spawn(program, pair.version)


def supervise(root):
    host = Host(root)
    if host.journal.exists():
        raise ValueError("Recover the previous Compose installation first")
    activate = False
    while True:
        child = None
        try:
            if host.selection.path.exists():
                child = launcher.switch(host.selection, host, activate=activate)
            else:
                initial = os.environ["CC_INITIAL_IMAGE"]
                version = command(sys.executable, "-I", str(BUILTIN), "--identity", timeout=15)
                if ((root / "paired.enabled").exists() or ":"+version+"@sha256:" not in initial
                        or host.compose("config", "--images", SERVICE) != initial):
                    raise ValueError("No verified starting pair for this installation")
                host.compose("up", "-d", "--no-build", SERVICE, timeout=3600)
                child = host.spawn(BUILTIN, version)
            child.stdin.write("run\n")
            child.stdin.flush()
            code = child.wait()
        finally:
            if child is not None:
                host.stop(child)
        if code not in (75, 76):
            raise RuntimeError("Unexpected updater exit")
        activate = code == 75
