"""Build small, versioned installation ZIPs using a verified multi-platform image."""
import argparse
from pathlib import Path
import re
import sys
from zipfile import ZipFile, ZIP_DEFLATED

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from listening import __version__
from cuckoocue.channels import kit

IMAGE = f"ghcr.io/wooo-li/cuckoocue:{__version__}"
COMMON = ("compose.yaml", "app-config.example.json", "LICENSE", "COPYING", "LICENSING.md",
          "NOTICE", "THIRD_PARTY_NOTICES.md", "tools/pre_upgrade.py", "tools/compose_update_worker.py")
COMPOSE = (".env.example", "compose.ma.yaml", "compose.full-stack.yaml", "tools/upgrade-compose.sh")
MAC = ("Install on Mac.command", "compose.ma-mac.yaml", "compose.mac-wifi.yaml",
       "listening/__init__.py", "listening/setup_library.py", "listening/host_speaker.py", "tools/mac_installer.py",
       "tools/mac_managed_ma.py", "tools/mac_login.py", "tools/mac_ma_network.py",
       "tools/mac_host_speaker.py", "tools/mac_package_runtime.py", "tools/receiver_http.py",
       "tools/mac_receiver_wizard.py", "tools/mac_speaker_family.py", "tools/mac_wifi_qr.js",
       "tools/bind_host_speaker.py", "tools/host_output_probe.py",
       "tools/v2-feasibility/macos-discovery/host.py", "tools/v2-feasibility/macos-discovery/guest.py")


def build(destination, digest, web_yaml):
    if not re.fullmatch("sha256:[a-f0-9]{64}", digest):
        raise ValueError("Expected a multi-platform image digest")
    locked_image = f"{IMAGE}@{digest}"
    web = web_yaml.read_bytes()
    updater = f"ghcr.io/wooo-li/cuckoocue:updater-{__version__}@sha256:"
    lines = [line.strip() for line in web.decode().splitlines()]
    if (f"CC_INITIAL_IMAGE: {locked_image}" not in lines
            or not any(re.fullmatch("image: " + re.escape(updater) + "[a-f0-9]{64}", line) for line in lines)):
        raise ValueError("Web-update YAML must pin the release's application and updater images")
    guides = f"https://github.com/wooo-li/english-listening-community/blob/v{__version__}/docs/installation"
    destination.mkdir(exist_ok=True, parents=True)
    native = __version__.startswith("5.")
    if native:
        guides += "-v5"
    kits = (("Compose", COMPOSE),) if native else (("Mac", MAC), ("Compose", COMPOSE))
    for kind, files in kits:
        name = kit(__version__) if kind == "Compose" else f"CuckooCue-{kind}-{__version__}"
        with ZipFile(destination / (name + ".zip"), "w", ZIP_DEFLATED) as archive:
            for filename in (*COMMON, *files):
                path = ROOT / filename
                if filename == "compose.yaml":
                    text = path.read_text()
                    if IMAGE not in text:
                        raise ValueError("Compose default must match the release version")
                    archive.writestr(name + "/" + filename, text.replace(IMAGE, locked_image))
                else:
                    archive.write(path, name + "/" + filename)
            archive.write(ROOT / "cuckoocue/update_network.py", name + "/tools/update_network.py")
            start = ""
            if kind == "Compose":
                archive.writestr(name + "/compose.web-updates.yaml", web)
                start = (
                    "New Linux household with web updates / Linux 全新安装并启用网页升级\n"
                    "This grants the updater control over the host Docker engine.\n"
                    "部署即授权更新程序管理主机上的 Docker。请在解压目录运行：\n"
                    "  docker compose -f compose.web-updates.yaml up -d\n"
                    "Open port 19098 on your server in a browser. 在浏览器打开服务器的 19098 端口。\n\n"
                    "For manual setup with custom paths or ports, follow the guides for compose.yaml.\n"
                    "已有家庭请按指南升级原实例；自定义目录或端口请按指南使用 compose.yaml。\n"
                    "For an existing household, follow the upgrade steps for its original installation.\n\n"
                )
            if native:
                start = ("Create a separate 5.x household. Never reuse 3.x projects, ports or storage.\n"
                         "请为 5.x 新建独立家庭，勿复用 3.x 项目、端口或存储。\n\n") + start
            archive.writestr(name + "/release-image.txt", locked_image + "\n")
            archive.writestr(name + "/START.txt", start + f"Installation and upgrades: {guides}.md\n安装与升级：{guides}.zh-CN.md\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("digest")
    parser.add_argument("--web-yaml", required=True, type=Path)
    parser.add_argument("--output", type=Path, default=Path("dist"))
    args = parser.parse_args()
    build(args.output, args.digest, args.web_yaml)
