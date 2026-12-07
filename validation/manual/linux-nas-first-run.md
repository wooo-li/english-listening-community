# Linux and NAS first-run acceptance

Tested locally on 2026-12-07 against Music Assistant 2.10.9. The host was an Ubuntu 24.04 LTS ARM64 VM with Docker Engine, Compose v2 and WebKitGTK MiniBrowser. Each route started with an empty CuckooCue data volume and a fresh browser session. The existing-server case reused the music service created in the first case. The second install of Music Assistant used another empty MA data volume.

| Route | Wizard and account actions observed | Text fields | Result |
| --- | --- | --- | --- |
| Ubuntu desktop, new music service, Chinese | 帮我安装 → 创建并连接 → 创建账号 (3) | New MA admin username and password, then household username, password and confirmation (5) | The packaged systemd watcher started MA. The setup created the shared music library and opened the signed-in 我的计划 page. |
| Existing music service, English | Connect · Music Assistant (cc-ubuntu-lab) → Sign In → Create account (3) | Existing MA username and password, then the same three household fields (5) | Discovery found the Ubuntu service. The real MA sign-in redirected to CuckooCue and opened My plans. |
| NAS Compose files on Ubuntu, new music service, Chinese | 帮我安装 → 下载音乐服务部署文件 → 已部署，继续 → 创建并连接 → 创建账号 (5) | The same five fields as the first case | The browser downloaded the actual second Compose file. Docker deployed it as a separate project. The signed-in plans page opened. |

Counts cover action buttons from the initial wizard page through the signed-in controls. They exclude entering text, test automation and platform-specific setup.

The Ubuntu browser also downloaded the preview DEB from a local release fixture in one click. Its SHA-256 matched the built package. GDebi installed the downloaded package from an uninstalled state in one click on **Install Package**. The test launched the installer through the packaged desktop entry. The harness opened the package and the desktop entry programmatically. Administrator authentication was supplied by the VM, so desktop menu navigation and any system password prompt are outside the click counts.

The NAS path used the same downloadable Compose files and Docker Engine on Ubuntu. The harness submitted the files to Docker. Clicks in a vendor's NAS container manager were not measured. Discovery probes service information on the LAN. All authorization, setup and writes targeted test instances. No playback or production deployment took place.

The artifacts were local preview builds with preloaded images. The Ubuntu test image was assembled from cached application and dependency layers. An offline export imported some Python files as empty; the original file contents were restored before acceptance. Release asset downloads from GitHub and pulls of a future published wizard image remain a release check. A cold install of Docker itself was outside the test.
