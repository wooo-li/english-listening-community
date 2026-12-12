# Linux speaker-only installer

[简体中文](linux-speaker-installer.zh-CN.md)

Both speaker packages were installed from a clean account on Ubuntu 24.04.5 virtual machines. Each receiver paired with Music Assistant 2.10.9, went offline at desktop sign-out and returned as the same idle player at the next sign-in.

| Desktop | Date | First observation of the same player online after sign-in |
| --- | --- | --- |
| ARM64 | 2026-12-11 | 0.6 seconds |
| Intel / AMD (amd64, emulated on Apple Silicon) | 2026-12-12 | 3.5 seconds |

These are individual measurements using silent virtual outputs. Neither test played audio. The local preview DEBs were built ahead of release. The public v3.0.8 release has no Linux speaker DEBs attached.

## ARM64 walkthrough

On 2026-12-11, a clean desktop user on an Ubuntu 24.04 ARM64 VM installed the locally built speaker DEB through a browser and the graphical package installer. The bilingual download pages were generated with the two prospective release attachments. Both packages were checked with dpkg-deb for package identity, version, architecture and desktop entry.

### From download to pairing

| Observed action | Input |
| --- | --- |
| On the Chinese download chooser, click Linux, then the arm64 speaker download. | None |
| Double-click the downloaded DEB in the file manager and click Install Package in GDebi. | None |
| In the system authorization dialog, select the desktop administrator, focus the password field and click OK after typing. GDebi downloaded nine dependencies and confirmed installation. | Ubuntu administrator password |
| Double-click CuckooCue Speaker in the Applications directory and confirm Execute in PCManFM. The desktop entry opened the setup page in WebKitGTK. | None |
| Select Install receiver only and click Continue. | None |
| Enter the independent Music Assistant address and click Connect to this address. | Music Assistant address |
| Enter the existing Music Assistant administrator credentials and click Sign In. The wizard displayed Speaker ready. | Music Assistant username and password |

The observed download, install, authorization and pairing actions above used eleven single clicks and two double-clicks. The count excludes navigating the file manager, selecting the desktop administrator with the keyboard, text entry and Ubuntu sign-in. Browser automation focused the three web text fields while entering their values. Other desktop environments can use a different package installer or omit the file manager’s Execute confirmation.

### Re-login

Music Assistant 2.10.9 ran independently on loopback inside the VM. The test desktop had a silent virtual audio sink. After a real desktop sign-out, the user session ended and Music Assistant showed the saved player as unavailable. After submitting the same Ubuntu user’s password to the login screen, polling observed the identical player ID available and idle within 0.6 seconds. The systemd user service had a new invocation ID, the wizard was closed, and the receiver reported one paired server, connected, with streaming off.

This test covers package installation, pairing and login recovery. Physical speaker output and cross-machine TLS pairing were outside this run.

## Intel / AMD walkthrough

On the English download page, choose Linux and the Intel / AMD (amd64) speaker package. In the file manager, double-click the DEB and select **Install Package** in GDebi. Enter the Ubuntu administrator password. The package manager reported version 3.0.8, architecture amd64.

Open **CuckooCue Speaker**, select **Install receiver only**, then choose **Continue**. Enter the independent test Music Assistant’s HTTPS address and sign in with its administrator account. The test desktop already trusted its test certificate. The wizard showed **Speaker ready** and Music Assistant listed one available, idle player.

Sign out to the Ubuntu login screen. Music Assistant marked the original player unavailable. Sign back in as the same user. Without opening the wizard or controls, the same player was available and idle about 3.5 seconds after submitting the login. The receiver client ID and paired server ID matched the first session, and the systemd user service had a new invocation ID. The receiver reported one paired server and streaming off.
