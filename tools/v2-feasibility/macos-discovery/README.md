# macOS startup discovery for a local Music Assistant instance

This helper supports the managed-install prototype using Docker Desktop for Mac, host networking, and the official Music Assistant server image with `mass` as PID 1. Run it once from the installer after the user has approved the local instance and a DLNA speaker has been identified. Pass the container name and the UPnP device identifier from discovery.

```sh
/usr/bin/python3 install.py --container "$MA_CONTAINER" --udn "$DISCOVERED_SPEAKER_UDN"
```

The Mac setup step shows a checked **Start English Listening when I log in to my Mac** checkbox (登录 Mac 后自动启动熏听). Applying it registers a once-per-login Docker Desktop start task and sets the managed container restart policy to `unless-stopped`. Unchecking it removes that task and sets the managed policy to `no`. The existing discovery agent can still assist a manually started server. Cancel exits before applying any changes.

A calling installer that has already collected this preference passes `--auto-start` or `--no-auto-start` to skip the native prompt. When deploying both containers, also pass `--listening-container "$LISTENING_CONTAINER"` for that installation's Compose listening-service. This step is for the managed local installation on macOS. Its login task belongs to the signed-in user.

The macOS user agent reconnects when the MA container starts. A small listener inside the container recognizes MA's own DLNA renderer searches. Each search triggers fresh SSDP discovery on the Mac's LAN interfaces. For the configured speaker, the agent forwards its response to MA's requesting socket after validating the device identifier and the local source of the description URL. MA performs its normal device registration. A later automatic MA search gives an unavailable speaker another opportunity to respond. This path requires a logged-in macOS user, running Docker Desktop, and local network access.

The discovery agent tracks one selected speaker. Re-running setup replaces its selection. The agent uses the local Docker CLI without MA credentials. Diagnostic events are in `~/Library/Logs/English Listening/ma-discovery.log`.

To unload the agent, run `launchctl bootout "gui/$(id -u)/org.english-listening.ma-discovery"`. To keep it unloaded on the next login, also remove its plist at `~/Library/LaunchAgents/org.english-listening.ma-discovery.plist`. The helper scripts are installed under `~/Library/Application Support/English Listening/ma-discovery/`.
