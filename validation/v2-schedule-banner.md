# 2.0.0.dev5 schedule status banner

Date: 2026-11-12. This record covers the implementation of the reviewed design,
not only the earlier interactive preview. See the [machine-readable record](v2-schedule-banner.json).

- Full browser suite: 216 passed across desktop light, mobile light and desktop dark.
- After the final Chinese copy change, 42 banner/language cases passed again.
- Backend suite: 287 passed locally and in the actual NAS runtime using a disposable
  `--network none` container; obsolete development locks remain removed.
- The actual NAS-served JavaScript was fetched and rendered with synthetic fixture
  state at 1280px and 390px. Off, pending enable and saved enable were verified;
  no household plan, account, speaker or playback command was sent by that check.
- Five UI assets and all required license materials passed wheel/source checks.

The new weekly banner is amber while disabled or awaiting Save, and teal only
when saved as enabled. In overview it is read-only. Edit shows a clear action
button instead of the small master switch. Enable/Disable changes remain local
drafts until Save; Undo and Cancel preserve the prior saved setting. Pending
disable explicitly says the existing schedule remains active until Save.
Seven day rules can still be edited while the master schedule is off, and manual
Listen now remains available. If an enabled plan has no enabled days, the helper
says so. Saved versus unsaved schedule summary is separate from plan-name edits.

The Simplified Chinese interface now uses the term for scheduled listening consistently in titles, actions, help text and service messages. English keys, action IDs, persisted flags,
resource names and backend timing semantics are unchanged. The standalone host
also supplies the pending clock icon used by the shared card.

The NAS v2-only upgrade retained the account and private config after an offline
SQLite/config backup. Original 1.0 container identities/start times and its service
config hash were unchanged. The v1 card was not deployed or modified. Private logs,
source hashes and screenshots are held outside Git.

The [architecture document](../docs/v2-architecture.md) describes actual hosting,
HTML rendering, storage and MA communications. Receiver onboarding, installers
and B&W Zeppelin acoustic acceptance remain pending work.


## Color refinement — 2.0.0.dev6

Pending enable now shares enabled teal; pending disable shares disabled amber.
The clock icon, pending title and Save helper remain. Computed browser colors for
background, border and icon are compared across off/pending-on/on/pending-off in
light, mobile and dark profiles; saved state still changes only after Save ACK.
All 6 affected browser cases passed across desktop light, mobile light and desktop dark.
The NAS-served asset was also rendered at desktop/mobile widths with synthetic
state; pending-enable and enabled computed colors matched. The v2 container is
healthy, account/config hashes were preserved, and the original four containers
and v1 configuration were unchanged. No household playback commands were sent.
The original dev5 results above describe the earlier color mapping.


## Daily switch draft preview — 2.0.0.dev7

The weekly editor now previews switch colors from its current draft. Pending
enable restores the normal checked-day color; individually unchecked days stay
gray. Undo and Cancel restore the appropriate saved colors. Pending disable
previews muted checked days, while its helper still states that the saved
schedule remains active until Save. No persisted flags or engine behavior change.

All 18 existing banner checks passed across desktop light, mobile light and
desktop dark. Additional visual checks covered actual computed switch colors,
single-day off, Undo, polling/language refresh, Save acknowledgement, pending
disable and Cancel. The NAS-served asset matched the candidate byte for byte
and passed the same three visual profiles using synthetic state. No household
plan or audio commands were sent. The NAS v2 instance was backed up before
upgrade; account/config hashes and the original four services were unchanged.


## Edit-only helper explanations — 2.0.0.dev8

Overview now keeps the weekly status icon and enabled/disabled title while hiding
the helper paragraph and its spacing. Edit shows the existing explanations for
saved and pending states. Save acknowledgement or Cancel returns to status-only
overview. Helper translations, accessibility IDs and scheduling semantics remain.

All 18 affected browser cases passed across desktop light, mobile light and
desktop dark. The actual NAS-served card matched the candidate byte for byte
and passed three-profile checks for overview/edit visibility, Save/Cancel and
the existing draft switch colors using synthetic state. No household plan or
audio commands were sent. The v2 container is healthy after a data backup, its
account/config hashes were preserved, and original services/config were unchanged.


## Remove duplicate header status — 2.0.0.dev9

The title area now keeps only Edit plan or its Editing indicator. The duplicate
Schedule label, enabled/disabled badge, header next-run line and their old grid
spacing/render writes were removed. The weekly banner remains the schedule
status location; Next session remains in Playback and progress.

All 216 existing UI cases passed across desktop light, mobile light and desktop
dark, including standalone HTTP save acknowledgements, editing, localization,
range rendering and Next session timezone behavior. The NAS-served card matched
the candidate byte for byte and passed three-profile synthetic checks for header
absence, Edit visibility, weekly status, Next session and draft/save transitions.
No household plan/audio commands were sent by these checks. The v2-only upgrade
retained account/config hashes after a backup, its container is healthy, and the
original four services and v1 configuration were unchanged.
