"""Service-user adapter for the installed native launcher and the active one-file build."""
from contextlib import closing
import json
import os
from pathlib import Path
import subprocess
import sys

from cuckoocue import paired_feed as feed, paired_launcher as launcher, update_protocol as protocol
from cuckoocue.installation import Installation
from cuckoocue import runtime_components as runtime
from cuckoocue.update_state import Journal
from listening.cutover import JOB, committed
from listening.store import Store
from listening.upgrade import exchange, FINISHED
from listening import __version__
import native_update as native


def journal(root):
    return Journal(root / "paired.sqlite3", native.KEY, sys.platform+"-"+native.runtime_machine(),
                   Installation.load(root).verify().instance)


def transfer_receipt(root, ledger):
    # Under offer.lock, transfer any pre-enrollment watermark before allowing
    # a concurrent online refresh to advance the journal.
    receipt = root / "paired-offer.json"
    if receipt.exists():
        ledger.observe(receipt.read_bytes())
        receipt.unlink()


def latest(root):
    ledger = journal(root)
    if not ledger.path.exists() and (root / "paired.enabled").exists():
        raise ValueError("Missing installed release journal")
    packet, record = feed.notice(native.KEY)
    # Remember withdrawals before the first download too. Never create an
    # empty boot journal just because the version panel was opened.
    with native.file_lock(root / "offer.lock"):
        if ledger.path.exists():
            transfer_receipt(root, ledger)
            ledger.observe(packet)
        else:
            from native_host import private_json
            receipt = root / "paired-offer.json"
            if receipt.exists():
                protocol.check_successor(protocol.verified(receipt.read_bytes(), native.KEY, online=False), record)
            private_json(receipt, json.loads(packet))
    if (record["min_launcher"] > protocol.PROTOCOL or not record["rollback"]
            or record["data_format"] != protocol.DATA_FORMAT):
        raise ValueError("Installer required")
    return record


def stage(root, version, pinned, progress):
    ledger = journal(root)
    feed.enroll(ledger, __version__, Path(sys.executable))
    with native.file_lock(root / "offer.lock"):
        transfer_receipt(root, ledger)
    record = feed.refresh(ledger, version=version, pinned=pinned)
    runtime.stage(root, record, ledger.target, ledger.status(), progress, probe)


def activate(root, *, installer=False):
    """This code travels with the signed child even under a 5.1.2 supervisor."""
    from native_build import COMPONENTS
    target = sys.platform+"-"+native.runtime_machine()
    items = protocol.components(__version__, target, COMPONENTS)
    binary = Path(sys.executable)
    bundled = binary.with_name(runtime.EXECUTABLE) if installer or not (root / "paired.sqlite3").exists() else None
    return runtime.activate(root, binary, items, bundled=bundled)


def probe(binary, version):
    try:
        actual = subprocess.check_output([binary, "--runtime-info"], text=True, timeout=native.IDENTITY_TIMEOUT,
                                         env={**os.environ, **native.ENV})
    except subprocess.TimeoutExpired:
        raise native.IdentityProbeTimeout from None
    info = json.loads(actual)
    if info["identity"] != native.identity(version):
        raise ValueError("Unexpected native runtime")
    return info["components"]


class Host:
    def __init__(self, root):
        self.root = root
        self.layout = Installation.load(root).verify()

    def exchange(self, fields):
        with closing(Store(self.layout.verify().database)) as db:
            return exchange(db, fields)

    def job(self):
        with closing(Store(self.layout.verify().database)) as db:
            return db.get(JOB)

    def files(self, pair):
        return dict(program=feed.program(self.root, pair))

    def start(self, pair, program):
        child = native.launch(program, self.root)
        try:
            if not native.ready(child, self.root, pair.version, paired=True):
                raise RuntimeError("Native pair failed health check")
            return child
        except BaseException:
            self.stop(child)
            raise

    def stop(self, child):
        native.reap(child, self.root)

    def help(self, job_id):
        self.exchange(dict(id=job_id, phase="needs_help"))


def supervise(root):
    host = Host(root)
    ledger = journal(root)
    activate = False
    while True:
        job = host.job()
        if job and not committed(job) and job["phase"] not in FINISHED:
            host.exchange(dict(id=job["id"], phase="failed"))
        if not ledger.path.exists():
            if (root / "paired.enabled").exists() or committed(job or {}):
                raise ValueError("Missing release selection. Repair required")
            from listening.releases import compare_release
            with closing(Store(host.layout.database)) as db:
                previous = db.get(native.ACTIVE)
                if previous and compare_release(__version__, previous[1]) == "new":
                    raise ValueError("Installer predates active service")
            child = native.launch(native.bootstrap(root), root)
        else:
            child = launcher.switch(ledger, host, activate=activate)
        code = child.wait()
        if code != 75:
            raise SystemExit(code)
        activate = True
