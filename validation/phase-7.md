# Native preview acceptance · 原生预览版验收

These checks never publish a 5.x build. Use only disposable users, application data, keys and isolated VMs. Never upload account files, logs containing setup links, snapshots, signing keys or VM disks.

| Environment | Reproduction and evidence |
| --- | --- |
| Mac arm64 | Run `python tools/check_native_cutover.py` with the project requirements and PyInstaller. Local temporary-key exercise passed on 2026-12-16. Test builds moved from 5.0.0.dev1 to 5.0.0 and rejected a downgrade. An unhealthy payload rolled back to 5.0.0.dev1. |
| Linux amd64 | The hosted preview workflow boots the same offline Ubuntu 24.04 QEMU disk twice. Compare both boot IDs, service version and a shortened test instance ID. A non-admin login must resolve the verified URL without reading the wizard link. |
| Linux arm64 | Exercise package install, account creation, process crash, restart, reinstall, signed cutover and rollback on Ubuntu. Machine reboot is still a separate check. |
| Windows x64 | The hosted Inno setup exercise checks service installation, restart and reinstall. Two temporary non-interactive standard-user logons check URL resolution and private-file denial. A physical reboot and graphical Start menu remain separate checks. |
| Music Assistant 2.10.9 | Run `python tools/check_native_ma.py` on Docker Desktop for Mac. Tested authorization and catalog read after the temporary session ended on an internal bridge with providers disabled. Does not test multicast discovery or audio. |
| Stable Compose | With the exact 3.0.9 fixture in the local cache, run `python tools/check_compose_recovery.py`. Local test passed with a disposable account, the same resolved image before and after recreation and a login after restoring the backup. The stable fixture does not represent a 5.x container release. |

Check the preview workflow for each commit. A missing result, failed user session, wrong version or changed identity blocks promotion. Keep the prior deployment stopped until a cold rollback is verified. A local signing fixture does not establish distribution trust. Production signing, a public feed and interactive device acceptance remain outside this rehearsal.

## 中文复现步骤

1. 只使用隔离账号、临时密钥和独立测试目录。Mac 运行上表签名演练，核对正常升级和故障回退后仍能登录原家庭，确认拒绝降级。临时密钥不能用于正式发布。
2. 在开发分支的原生预览工作流查看 Windows 和两种 Linux 架构结果。Linux amd64 的两次启动应使用不同的开机 ID、同一个实例和版本。普通用户应能打开原控制页，不能读取首次授权链接。Windows 的两个登录会话不等同于实体机重启。
3. 在 Mac 的 Docker Desktop 用上表脚本单独检查真实 MA 授权和稳定版容器重建。测试不会播放音频。不要上传账号、日志中的授权链接、备份或虚拟机磁盘。
4. 缺少验收记录、实例不一致或不能回退时，继续保留预览状态。Mac 整机重启、Windows 图形界面注销和重启、Linux arm64 整机重启、真实家庭迁移仍需单独验收。
