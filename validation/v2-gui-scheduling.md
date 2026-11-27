# 2.0.0.dev4: GUI-controlled scheduling

Date: 2026-11-12. The user superseded the earlier restricted profile: both versions
are development environments, and the user controls each plan in its GUI and
accepts conflicts on shared MA devices. See the [machine-readable record](v2-gui-scheduling.json).

The app now always uses the normal MA adapter and normal engine scheduler. The
retired Web allowlist module and environment schedule guards are removed. Old
`dev_mode` and `dev_player_ids` JSON keys are accepted only to migrate old files;
they do not create runtime settings. The NAS config has had both keys removed.
The UI no longer shows a development notice or disables the Schedule switch.

| Gate | Result |
| --- | --- |
| Backend on Mac Python 3.13.5 | 287 passed |
| Backend in actual NAS Python 3.14.7 runtime | 287 passed, disposable network-isolated test container |
| Standalone browser regression | 51 passed across desktop light, mobile light and desktop dark |
| Actual NAS HTTP save path | Ephemeral QA account/plan enabled for a future time, next_run present, then disabled successfully |
| Actual MA output catalog | Three registered outputs exposed without the former dedicated-Web filter |
| MA mutations in live QA | Zero; the check rejects every non-read MA command before transport |
| Upgrade | Private SQLite/config backup made; account, ordinary config and every saved plan enable flag preserved |
| Real plans after upgrade | All three remain disabled; none was enabled by deployment |
| Original 1.0 | Four original container IDs/start times and the service config hash unchanged |
| Source artifacts | License materials and all five UI assets verified in wheel/source archive |

The new positive tests save enabled state and a future next_run, actually start
an enabled session at fake due time through a fake MA, prevent a disabled plan
from starting, preserve saved flags on restart, and prove retired JSON fields
cannot reintroduce restrictions. Obsolete tests of the removed guards were
retired rather than counted as current coverage. Browser cases verify that the
normal switch remains editable through polling/language changes and affects
saved state only after Save.

Live QA uses a temporary database and background=False, then deletes its state.
It does not change the main household account, main plans or shared playlists.
No physical audio test was performed. Ordinary online/busy/queue-ownership and
output-switch checks remain, and each instance still has one active plan.
There is no new cross-instance playback arbiter; the user manages overlap.

This change removes the lock from the existing UI. The new enabled/disabled
status-banner design is still a design preview and is not implemented here.
