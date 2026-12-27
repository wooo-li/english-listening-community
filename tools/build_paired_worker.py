"""Byte-identical portable updater for the launcher image and offline signing."""
from io import BytesIO
from zipfile import ZipFile, ZipInfo


def build(root, version):
    out = BytesIO()
    with ZipFile(out, "w") as archive:
        def add(name, text):
            item = ZipInfo(name)
            item.create_system = 3
            item.external_attr = 0o100644 << 16
            archive.writestr(item, text.encode())
        add("__main__.py", "from nas_paired_worker import main\nmain()\n")
        add("cuckoocue/__init__.py", "")
        for module in ("update_protocol", "update_state", "paired_feed", "update_network"):
            filename = "cuckoocue/"+module+".py"
            add(filename, (root/filename).read_text(encoding="utf-8"))
        for filename in ("compose_update_worker.py", "nas_paired_worker.py"):
            add(filename, (root/"tools"/filename).read_text(encoding="utf-8"))
        script = (root/"tools/pre_upgrade.py").read_text(encoding="utf-8")
        add("nas_build.py", f"VERSION = {version!r}\nPREFLIGHT = {script!r}\n")
    return out.getvalue()
