# Windows speaker-only installer

On 2026-12-10, a fresh standard user on a Windows 11 ARM64 VM ran the unsigned x64 preview installer against an isolated Music Assistant 2.10.9 server. The server initially listed no players. The test CA was trusted only by the temporary Windows user. The VM clock initially lagged by eight hours and correctly failed certificate validation. The successful run used the corrected guest clock and the same certificate and installer.

## Pairing

| Action in the English interface | User input |
| --- | --- |
| Double-click the downloaded EXE. | None |
| Select **Install receiver only** and click **Continue**. | None |
| Click the address field and then **Connect to this address**. | Music Assistant HTTPS address |
| Enter the username in the focused field, click the password field, then click **Sign In**. | Music Assistant username and password |

The wizard displayed **Speaker ready**. The successful path took one double-click and six single clicks. Tab was also used once to bring **Sign In** into view. This count starts with the downloaded file and excludes browser onboarding, browser prompts, test certificate setup and Windows sign-in. The file was staged on the VM, so this run does not measure SmartScreen prompts after a public browser download.

## Sign out and sign back in

1. Close the wizard. The receiver reported paired and connected, with streaming off. Music Assistant showed one available, idle player.
2. Sign out of Windows. The established Sendspin connection closed and remained disconnected until the next sign-in.
3. Sign in again as the same Windows user. Without opening the installer or control page, a new Sendspin connection appeared about 1.2 seconds after submitting the Windows password. This measures the transport connection. A separate Music Assistant query then confirmed one available, idle player with the same player ID and Sendspin client identity.

No playback was started. Physical Windows speaker output remains a separate listening test.
