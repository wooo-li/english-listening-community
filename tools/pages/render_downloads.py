"""Render static download links from the attachments on a single stable release."""
from html import escape
import json
from pathlib import Path
from string import Template

DIRECTORY = Path(__file__).parent
REPO = "https://github.com/wooo-li/english-listening-community"
ROUTES = {"Windows": "./", "Mac": "mac.html", "Linux": "linux.html", "NAS": "nas.html"}


def download_card(title, description, action, url, size=0, icon="brand-glyph"):
    amount = f'{size / 1_000_000:.1f} MB' if size >= 1_000_000 else f'{max(1, round(size / 1000))} kB'
    if url.endswith(".yaml"):
        amount += " · YAML"
    detail = f'<small>{amount}</small>' if size else ''
    return (f'<a class="choice" href="{escape(url, quote=True)}"><span aria-hidden="true" class="glyph {icon}"></span>'
            f'<h2>{escape(title)}</h2><p>{escape(description)}</p>'
            f'<span class="action">{escape(action)} {"↓" if size else "→"}</span>{detail}</a>')


def platform_choices(options, assets, version, language, guide):
    from cuckoocue.channels import kit
    zh = language == "zh"
    cards = []
    for option in options:
        title, description, action = option[language]
        icon = option.get("icon", "brand-glyph")
        if option["asset"] is None:
            # The Linux speaker builder emits separate DEBs for each processor.
            labels = {"amd64": "Intel / AMD", "arm64": "ARM"}
            found = False
            for arch, cpu in labels.items():
                asset = assets.get(f"english-listening-receiver_{version}_{arch}.deb")
                if asset:
                    found = True
                    cards.append(download_card(title, f"Debian / Ubuntu · {cpu} ({arch})",
                                               "下载扬声器 DEB" if zh else "Download speaker DEB",
                                               asset["browser_download_url"], asset["size"], icon))
            if not found:
                anchor = "让另一台电脑当音箱" if zh else "use-another-computer-as-a-speaker"
                cards.append(download_card(title, description, action, guide + "#" + anchor, icon=icon))
            continue
        asset = assets.get(option["asset"].format(version=version, compose=kit(version)))
        if asset:
            cards.append(download_card(title, description, action, asset["browser_download_url"], asset["size"], icon))
    if not cards:
        return '<p>' + ('此版本没有适用于该平台的安装包。' if zh else 'This release has no installer for this platform.') + '</p>'
    return '\n'.join(cards)


def render(destination, release, site_url, *, major="3"):
    from cuckoocue.channels import newest, select
    release = newest(release, major)
    status, _ = select(release, major)
    if status != "available":
        raise ValueError("No compatible stable installation kit: " + status)
    tag = release["tag_name"]
    base = f"{REPO}/releases/download/{tag}/"
    assets = {a["name"]: a for a in release["assets"]
              if isinstance(a, dict) and a.get("state") == "uploaded" and type(a.get("size")) is int
              and a["size"] > 0 and isinstance(a.get("name"), str)
              and a.get("browser_download_url") == base + a["name"]}
    template = Template((DIRECTORY / "download.html").read_text(encoding="utf-8"))
    catalog = json.loads((DIRECTORY / "downloads.json").read_text(encoding="utf-8"))
    if major == "5":
        catalog = json.loads((DIRECTORY / "downloads-v5.json").read_text(encoding="utf-8"))
    for language in ("en", "zh"):
        zh = language == "zh"
        prefix, other = ("zh/install/", "install/") if zh else ("install/", "zh/install/")
        root = "../../" if zh else "../"
        directory = destination / prefix
        directory.mkdir(parents=True, exist_ok=True)
        suffix = "-v5" if major == "5" else ""
        guide = f'{REPO}/blob/{tag}/docs/installation{suffix}{".zh-CN" if zh else ""}.md'
        for platform, options in catalog.items():
            route = ROUTES[platform]
            filename = "index.html" if route == "./" else route
            url_suffix = "" if route == "./" else route
            links = []
            for name, href in ROUTES.items():
                current = ' aria-current="page"' if name == platform else ''
                links.append(f'<a href="{href}"{current}>{name}</a>')
            speaker_test_link = ""
            if platform == "Linux" and major == "3":
                report = "linux-speaker-installer.zh-CN.md" if zh else "linux-speaker-installer.md"
                label = "Ubuntu 扬声器安装与登录验证" if zh else "Ubuntu speaker installation and sign-in tests"
                speaker_test_link = f'<p><a href="{REPO}/blob/main/validation/{report}">{label}</a></p>'
            notice = ""
            if major == "5":
                migration = f'{REPO}/blob/{tag}/docs/migration{".zh-CN" if zh else ""}.md'
                message = ("已有 3.x 家庭？保留原安装，5.x 不会自动迁移计划和进度。" if zh else
                           "Already on 3.x? Keep your installation. A new server starts without your plans or progress.")
                label = "查看迁移指南" if zh else "View migration guide"
                notice = f'<p>{message} <a href="{migration}">{label}</a></p>'
                if int(tag.split(".")[1]) >= 1:
                    # v5.1.0 predates this guide. Keep it reachable from existing installations.
                    path = "upgrade-from-5.0" + (".zh-CN" if zh else "") + ".md"
                    label = "从 5.0 升级？查看操作步骤" if zh else "Upgrading from 5.0? View instructions"
                    notice = f'<p><a href="{REPO}/blob/main/docs/{path}#{platform.lower()}">{label}</a></p>' + notice
            page = template.substitute(
                notice=notice,
                speaker_test_link=speaker_test_link,
                lang="zh-CN" if zh else "en", other_lang="en" if zh else "zh-CN",
                title="下载布谷铃" if zh else "Download CuckooCue", platform=platform, tag=tag,
                brand="布谷铃 · CuckooCue" if zh else "CuckooCue", root=root,
                canonical=site_url + prefix + url_suffix, other_canonical=site_url + other + url_suffix,
                other_page=root + other + url_suffix, other_label="English" if zh else "简体中文",
                back="返回首页" if zh else "Back to home", platform_label="安装平台" if zh else "Installation platform",
                navigation="\n".join(links), choices=platform_choices(options, assets, tag[1:], language, guide),
                guide=guide, guide_label="安装指南" if zh else "Installation guide",
                release_url=f"{REPO}/releases/tag/{tag}", release_label="全部发布文件" if zh else "All release files",
            )
            (directory / filename).write_text(page, encoding="utf-8")
