# Windows desktop installer preview acceptance

The December 8, 2026 tests used a 3.0.3-based preview. A double-click counts as one action. Counts exclude test preparation, switching windows and operating-system prompts unless explicitly included.

## Windows 11 x64 physical PC

With WSL 2 and Docker Desktop installed, the application image cached, Docker stopped and the household configuration empty, the operator:

1. Opened the installer.
2. Selected **Install and open**. The launcher started Docker Desktop and waited for the Linux engine before assigning ports.
3. Selected the optional **Open in Microsoft Edge** link.
4. Selected **Connect** beside the automatically discovered test Music Assistant.
5. Signed in to Music Assistant.
6. Created a household account. **My plans** opened and the expected playlist was visible in **Library**.

Five fields were filled in: the music service username and password, and the household username, password and confirmation. The wizard required no address, port, token or terminal command. The service was healthy about 75 seconds after Docker was stopped. This timing excludes downloading Docker and the image.

After closing the tab, the operator opened Start, searched for CuckooCue and selected it (two activations and one search term). The same account remained signed in and the same playlist appeared. Edge was remembered when explicitly selected. A separate check verified reopening in the system's default browser.

The first uncached run needed administrator help to enable WSL 2 and Virtual Machine Platform, a Windows restart and correction of an obsolete proxy before the image could download. The six-action count covers the prepared machine only. No audio playback was requested.

At the same remote-desktop display scaling, the corrected native welcome screen showed its entire heading, description and primary action in Simplified Chinese and English without scrolling. This final check exercised the welcome screen only.

## Windows 11 ARM64 virtual machine

With Docker absent, three actions opened the official ARM64 Docker download. Following the all-users installation path reached the Docker restart prompt in eight actions, including Windows administrator approval. After guest restart, the Start menu entry reused the saved configuration. The guest lacked nested virtualization, so this run covers the launcher and prerequisite handoff only.

The shared browser wizard was also tested with an isolated Linux Docker host using both an existing and a new Music Assistant. Physical Windows acceptance covers the existing-service path.
