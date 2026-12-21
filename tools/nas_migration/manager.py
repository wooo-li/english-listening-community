"""Trusted SSH controller for a single NAS household. No shell input from HTTP."""
from contextlib import contextmanager
from hashlib import sha256
import json
from pathlib import PurePosixPath
import re
import shlex
import subprocess
import time
from urllib.parse import urlsplit

from .launcher import Remote, Stop
from .transaction import migrate


def digest(data):
    return sha256(data.encode()).hexdigest()


def require(condition, code="changed"):
    if not condition:
        raise Stop(code)


def mount_edit(original, source, target, service, resolve):
    """Only accept an edit whose entire resolved Compose delta is one bind."""
    model = resolve(original)
    binds = [v for v in model["services"][service]["volumes"]
             if v["target"] == "/media/english" and v["type"] == "bind"]
    require(len(binds) == 1 and binds[0]["source"] == source, "mount")
    binds[0]["source"] = target
    # A shared Compose variable can also feed other services. Replace just
    # one source scalar in the project file and leave its .env value intact.
    variable = re.compile(
        r"""^[ \t]*(?:-[ \t]+)?source:[ \t]*(?P<quote>["']?)"""
        r"""(?P<path>\$\{[A-Za-z_][A-Za-z0-9_]*\})(?P=quote)[ \t]*(?:#.*)?$""",
        re.MULTILINE,
    )
    spans = [m.span() for m in re.finditer(re.escape(source), original)]
    spans.extend(m.span("path") for m in variable.finditer(original))
    for start, end in spans:
        candidate = original[:start] + target + original[end:]
        if resolve(candidate) == model:
            return candidate
    raise Stop("mount")


# Run inside the selected app. Credentials stay on the NAS.
APP = """
import json, sys
from urllib.request import Request, urlopen
cfg=json.load(open('/data/config.json'))
def get(req):
    return json.load(urlopen(req, timeout=4))
url='http://127.0.0.1:'+str(cfg.get('port',8098))
if get(url+'/health') != {'status':'ok','version':sys.argv[1]}: sys.exit(1)
if not get(url+'/auth/status')['configured'] or urlopen(url+'/',timeout=4).status!=200: sys.exit(2)
providers=get(Request(cfg['ma_url'].rstrip('/')+'/api',
    data=b'{"message_id":"migration","command":"providers","args":{}}',
    headers={'Content-Type':'application/json','Authorization':'Bearer '+cfg['ma_token']}))
if not any(p['instance_id']==cfg['provider_id'] and p['available'] for p in providers): sys.exit(3)
"""
# A supervisor can keep running after its update worker exits. Read the
# application's real heartbeat without invoking the command that writes it.
HEARTBEAT = """
import sqlite3, time
db = sqlite3.connect("file:/data/listening.sqlite3?mode=ro", uri=True, timeout=3)
row = db.execute("SELECT value FROM state WHERE key='upgrade:worker'").fetchone()
print(time.time(), float(row[0]) if row else 0)
"""
MA = """
import json, pathlib, sys
from urllib.request import urlopen
if not json.load(urlopen('http://127.0.0.1:8095/info',timeout=4))['onboard_done']: sys.exit(1)
for path in pathlib.Path('/media/english').rglob('*'):
    if path.is_file():
        with path.open('rb') as stream: stream.read(1)
"""


class Manager:
    def __init__(self, profile):
        self.worker = Remote(profile)
        self.p = p = profile
        self.review = None
        self.old, self.new = p["old"], p["new"]
        self.audio = p["root"] + "/prod/audio"
        self.file = p["ma_file"]
        self.control = p["control"]
        self.journal = self.control + "/migration-state.json"
        self.url = p.get("url", "")
        require(not self.url or (urlsplit(self.url).scheme in ("http", "https")
                                 and urlsplit(self.url).hostname), "invalid")
        names = [self.old, self.new, *[p[k] for k in ("old_updater", "new_updater") if p.get(k)]]
        require(set(names) == set(p["stop"]) and len(set(names + [p["ma"]])) == len(names)+1)
        require(all(re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]*", n)
                    for n in names + [p["ma"], p["ma_project"], p["ma_service"], *p["projects"]]))
        require(p["ma_project"] not in p["projects"] and len(p["projects"]) >= 2)
        require(re.fullmatch("sha256:[a-f0-9]{64}", p["target_image"])
                and re.fullmatch(r"5\.\d+\.\d+(?:rc\d+)?", p["target_version"]))
        for name in ("ma_file", "control", "root"):
            path = PurePosixPath(p[name])
            require(path.is_absolute() and str(path) == p[name] and len(path.parts) >= 3
                    and ".." not in path.parts and not re.search(r'[:$\r\n"]', p[name]))
        require(type(p.get("mixed_owner", False)) is bool and type(p["lab"]) is bool)
        if p["lab"]:
            prefix = p["lab_network"]
            require(re.fullmatch("cc-[a-z0-9-]+", prefix) and all(
                n.startswith(prefix+"-") for n in names + [p["ma"], p["ma_project"], *p["projects"]]))
            require(not self.url, "invalid")
            require(all(prefix in p[k] for k in ("data", "audio", "settings", "root", "ma_file", "control")))
        control = PurePosixPath(self.control)
        for key in ("root", "audio", "data", "settings", "ma_file"):
            path = PurePosixPath(p[key])
            require(not control.is_relative_to(path) and not path.is_relative_to(control))
        self.compose = ("compose", "-p", p["ma_project"], "--project-directory",
                        str(PurePosixPath(self.file).parent), "-f")

    @staticmethod
    def fail(code):
        raise Stop(code)

    def __call__(self, action, progress):
        # Detect a restricted source without ever changing its owner or mode.
        if "mixed_owner" not in self.p:
            can_read = self.run("run", "--rm", "--pull=never", "--network=none",
                                "--read-only", "--cap-drop=ALL",
                                "--mount", "type=bind,src="+self.p["data"]+",dst=/original,readonly",
                                "--entrypoint", "sh", self.p["image"], "-c",
                                "if test -r /original/config.json && test -r /original/listening.sqlite3; "
                                "then echo ok; else echo restricted; fi")
            self.worker.read_private = can_read.strip() == "restricted"
        result = migrate(self, action, progress)
        if result["stage"] == "initial":
            self.review = {k: v for k, v in result.items() if k != "stage"}
        return result

    def resume(self, wizard):
        try:
            state = self.load()
        except (OSError, subprocess.SubprocessError, Stop, ValueError):
            wizard.state["error"] = "access"
            return
        if state:
            wizard.start("check")

    def run(self, *args, data="", timeout=60):
        return subprocess.run(self.worker.cmd(*args), input=data, text=True, timeout=timeout,
                              stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, check=True).stdout

    def shell(self, script, *args, data=""):
        cmd = self.worker.cmd()
        cmd[-1] = shlex.join(["sh", "-ec", "umask 077; " + script, "migration", *args])
        return subprocess.run(cmd, input=data, text=True, timeout=30, stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL, check=True).stdout

    @contextmanager
    def lock(self):
        # A Docker name is unique even across clients. EOF releases the lease.
        name = "cc-migrate-" + digest(self.old)[:20]
        args = ("run", "--rm", "-i", "--pull=never", "--network=none", "--read-only",
                "--cap-drop=ALL", "--name", name, "--entrypoint", "sh", self.p["image"],
                "-c", "echo ready; cat >/dev/null")
        with subprocess.Popen(self.worker.cmd(*args), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL) as child:
            require(child.stdout.readline() == b"ready\n", "running")
            try:
                yield
            finally:
                child.stdin.close()

    def load(self):
        raw = self.shell('test ! -L "$1"; if test -e "$1"; then cat "$1"; else echo "{}"; fi', self.journal)
        entry = json.loads(raw)
        require(not entry or entry["identity"] == self.worker.identity, "recovery")
        return entry

    def write(self, path, text, expected=""):
        self.shell('''test ! -L "$1"
            tmp=$(mktemp "$1.XXXXXX")
            chmod 600 "$tmp"
            cat > "$tmp"
            test "$(sha256sum "$tmp" | cut -d " " -f1)" = "$3"
            if test -n "$2"; then
                test "$(sha256sum "$1" | cut -d " " -f1)" = "$2"
            else test ! -e "$1"; fi
            mv -f "$tmp" "$1"
            sync''', path, expected, digest(text), data=text)

    def save(self, entry, stage):
        previous = digest(json.dumps(entry)) if "stage" in entry else ""
        if not previous:
            self.shell('test ! -L "$1"; if test ! -e "$1"; then mkdir -m 700 "$1"; fi; test "$(stat -c %a "$1")" = 700', self.control)
            old = self.read_file()
            require(digest(old) == entry["before"])
            self.write(self.control + "/ma.original", old)
        self.write(self.journal, json.dumps(dict(entry, stage=stage)), previous)
        entry["stage"] = stage

    def read_file(self):
        return self.shell('test -f "$1" && test ! -L "$1" && test -w "$1" || exit 1; cat "$1"', self.file)

    def resolve(self, data):
        return json.loads(self.run(*self.compose, "-", "config", "--format", "json", data=data))

    def edit(self, original):
        return mount_edit(original, self.p["audio"], self.audio, self.p["ma_service"], self.resolve)

    def container(self, name):
        cid = self.run("ps", "-aq", "--no-trunc", "--filter", "name=^/"+name+"$")
        if not cid.strip():
            return None
        obj = json.loads(self.run("inspect", "--type=container", cid.strip()))[0]
        require(obj["Name"] == "/"+name)
        if self.p["lab"]:
            networks = obj["NetworkSettings"]["Networks"]
            lab = self.p["lab_network"]
            require(set(networks) in ({"none"}, {lab})
                    and obj["HostConfig"]["NetworkMode"] in ("none", lab, networks.get(lab, {}).get("NetworkID"))
                    and not obj["HostConfig"].get("PortBindings"), "invalid")
        return obj

    def app(self, new):
        obj = self.container(self.new if new else self.old)
        if obj:
            p = self.p
            require(obj["Image"] == p["target_image" if new else "image"])
            require(obj["Config"]["User"] in ("", "0", "0:0", "root"), "permissions")
            for dst, key in (("/data", "data"), ("/media/english", "audio")):
                source = p["root"] + "/prod/" + key if new else p[key]
                mount = next(m for m in obj["Mounts"] if m["Destination"] == dst)
                if mount["Type"] == "volume":
                    opts = json.loads(self.run("volume", "inspect", mount["Name"]))[0]["Options"]
                    require(opts["o"] == "bind" and opts["device"] == source)
                else:
                    require(mount["Type"] == "bind" and mount["Source"] == source)
            require(obj["HostConfig"]["RestartPolicy"]["Name"] in ("no", "unless-stopped", ""))
        return obj

    def updater(self, new):
        name = self.p.get("new_updater" if new else "old_updater")
        if name:
            obj = self.container(name)
            require(obj and obj["Config"]["Labels"]["com.docker.compose.project"] in self.p["projects"]
                    and obj["Config"]["Labels"]["com.docker.compose.service"] == "updater"
                    and obj["HostConfig"]["RestartPolicy"]["Name"] in ("no", "unless-stopped"))
            return obj

    def music(self, path):
        obj = self.container(self.p["ma"])
        require(obj and obj["State"]["Running"] and self.worker.peer() == (obj["Id"], path), "mount")
        labels = obj["Config"]["Labels"]
        for key in ("project", "service"):
            require(labels["com.docker.compose."+key] == self.p["ma_"+key], "mount")
        require(labels["com.docker.compose.project.config_files"] == self.file, "mount")
        require(obj["Config"]["User"] in ("", "0", "0:0", "root"), "permissions")
        return obj

    def inspect(self):
        p = self.p
        if p["lab"]:
            require(self.run("network", "inspect", "-f", "{{.Internal}}", p["lab_network"]).strip() == "true")
        self.shell('test ! -e "$1" && test ! -L "$1"', p["root"])
        require(not self.app(True))
        if not p["lab"]:
            require(p.get("old_updater") and p.get("new_updater") or
                    not p.get("old_updater") and not p.get("new_updater"), "invalid")
        require(self.run("image", "inspect", "-f", "{{.Id}}", p["target_image"]).strip() == p["target_image"])
        target = self.updater(True)
        require(not target or not target["State"]["Running"])
        old = self.app(False)
        require(old and old["State"]["Running"])
        owner = self.updater(False)
        require(not owner or owner["State"]["Running"])
        ma = self.music(p["audio"])
        require(self.run("image", "inspect", "-f", "{{.Config.User}}", p["target_image"]).strip()
                in ("", "0", "0:0", "root", "<no value>"), "permissions")
        original = self.read_file()
        updated = self.edit(original)
        require(self.run(*self.compose, self.file, "config", "--hash", p["ma_service"]).split()[-1]
                == ma["Config"]["Labels"]["com.docker.compose.config-hash"], "mount")
        require(self.run("image", "inspect", "-f", "{{.Id}}", ma["Config"]["Image"]).strip() == ma["Image"])
        version = self.run("run", "--rm", "--network=none", "--read-only", "--cap-drop=ALL",
                           "--pull=never", "--entrypoint", "python", p["target_image"], "-B", "-m",
                           "listening", "--version")
        require(version.strip() == p["target_version"])
        self.verify(False)
        result = self.worker("survey", lambda _: None)
        return dict(identity=self.worker.identity, before=digest(original), after=digest(updated),
                    source=old["Id"], music=ma["Id"], ma_image=ma["Image"], stats=result["stats"])

    def workspace(self):
        # Docker creates only a fresh, dedicated bind. Never chmod a source or share.
        self.shell('test ! -e "$1" && test ! -L "$1"', self.p["root"])
        self.run("run", "--rm", "--pull=never", "--network=none", "--read-only", "--cap-drop=ALL",
                 "--volume", self.p["root"]+":/work", "--entrypoint", "python", self.p["image"], "-IBc",
                 "import os; os.listdir('/work') and exit(1); os.chmod('/work',0o700)")

    def park(self, new):
        if not new:
            entry = self.load()
            require(self.app(False)["Id"] == entry["source"] and
                    self.music(self.p["audio"])["Id"] == entry["music"])
        owner = self.updater(new)
        if owner and owner["State"]["Running"]:
            self.run("stop", "-t", "65", owner["Id"], timeout=85)
        obj = self.app(new)
        if obj and obj["State"]["Running"]:
            self.run("stop", "-t", "35", obj["Id"])
        self.worker.parked()

    def mount(self, new, entry):
        self.worker.parked()
        p = self.p
        original = self.shell('cat "$1"', self.control + "/ma.original")
        require(digest(original) == entry["before"])
        current = self.read_file()
        require(digest(current) in (entry["before"], entry["after"]))
        wanted = self.edit(original) if new else original
        require(digest(wanted) == entry["after" if new else "before"])
        obj = self.container(p["ma"])
        if obj:
            require(obj["Image"] == entry["ma_image"])
        image = self.resolve(wanted)["services"][p["ma_service"]]["image"]
        require(self.run("image", "inspect", "-f", "{{.Id}}", image).strip() == entry["ma_image"])
        if current != wanted:
            self.write(self.file, wanted, digest(current))
        self.run(*self.compose, self.file, "up", "-d", "--no-deps", "--no-build",
                 "--pull", "never", p["ma_service"], timeout=120)
        ma = self.music(self.audio if new else p["audio"])
        require(ma["Image"] == entry["ma_image"])
        self.wait(ma, MA)

    def start(self, new):
        p = self.p
        other = self.app(not new)
        require(not other or not other["State"]["Running"])
        peer_owner = self.updater(not new)
        require(not peer_owner or not peer_owner["State"]["Running"])
        self.music(self.audio if new else p["audio"])
        owner = self.updater(new)
        if owner:
            if not owner["State"]["Running"]:
                self.run("start", owner["Id"])
            return
        obj = self.app(new)
        if new and not obj:
            self.worker.parked()
            self.run("create", "--name", self.new, "--network", p["lab_network"] if p["lab"] else "host",
                     "--restart", "no" if p["lab"] else "unless-stopped", "--pull=never",
                     "--mount", "type=bind,src="+p["root"]+"/prod/data,dst=/data",
                     "--mount", "type=bind,src="+self.audio+",dst=/media/english", p["target_image"])
            obj = self.app(True)
        require(obj)
        if not obj["State"]["Running"]:
            self.run("start", obj["Id"])

    def wait(self, obj, code, *args):
        for _ in range(30):
            try:
                self.run("exec", obj["Id"], "python", "-IBc", code, *args, timeout=16)
                return
            except subprocess.CalledProcessError:
                time.sleep(1)
        raise Stop("health")

    def wait_for_worker(self, obj):
        # Compare times on the NAS only. An unexpired lease from the previous
        # process is insufficient, even when rolling back to its original DB.
        started = None
        for _ in range(16):
            now, beat = map(float, self.run("exec", obj["Id"], "python", "-IBc", HEARTBEAT,
                                           timeout=10).split())
            if started is None:
                started = now
            if started < beat <= now and now - beat < 45:
                return
            time.sleep(2)
        raise Stop("health")

    def verify(self, new):
        other = self.app(not new)
        require(not other or not other["State"]["Running"])
        owner, peer = self.updater(new), self.updater(not new)
        require((not owner or owner["State"]["Running"]) and (not peer or not peer["State"]["Running"]))
        self.wait(self.music(self.audio if new else self.p["audio"]), MA)
        for _ in range(30):
            obj = self.app(new)
            if obj and obj["State"]["Running"]:
                self.wait(obj, APP, self.p["target_version" if new else "version"])
                if owner:
                    self.wait_for_worker(obj)
                    current = self.updater(new)
                    require(current["State"]["Running"] and current["Id"] == owner["Id"]
                            and current["State"]["StartedAt"] == owner["State"]["StartedAt"]
                            and self.app(new)["Id"] == obj["Id"], "health")
                return
            time.sleep(1)
        raise Stop("health")
