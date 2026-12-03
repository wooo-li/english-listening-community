# 2.0.0.dev2 language switching verification

Date: 2026-11-12. See the [machine-readable record](v2-language-switching.json).
This change adds live standalone language preference without changing audio,
schedules, account ownership or plan semantics.

| Gate | Result |
| --- | --- |
| Backend on Mac Python 3.13.5 | 298 passed |
| Backend in actual NAS Python 3.14.7 candidate runtime | 298 passed in a disposable `--network none` container |
| Relevant browser suites | 84 cases passed across desktop light, mobile light and desktop dark (78 integration cases plus 6 additional asynchronous error cases) |
| Actual NAS public login/setup page | Desktop 1280px and mobile 390px: manual English/Chinese switching and preference persistence after reload passed; zero page errors or mutation requests |
| Wheel/source archive | Five UI assets match source, required licensing metadata/materials retained, generated SDK and installed dependencies excluded |
| Deployment upgrade | Private SQLite/config backup made; existing account/config hashes preserved; no database reset or schema migration |
| Stable 1.0 | Four container IDs/start times and 1.0 service config hash unchanged |

The picker is available before sign-in and on standalone controls and Library.
Automatic follows the browser; explicit English or Simplified Chinese overrides it. Browser
storage is scoped to this origin; other tabs receive changes immediately. Blocked
storage still permits switching on the current page. HA-mode Library keeps its
existing HA-user locale protocol and does not show this standalone picker.

Tests retain plan drafts and active input focus, credential fields, selected
files, upload requests and ordered previews. Changing language does not save a
plan, issue playback commands or submit duplicate uploads. A delayed failed
command is shown in the newly selected language exactly once. Unknown technical
errors and real user resource names remain unchanged, including names matching
system labels. Explicit descriptors distinguish generated device labels from
user-authored names.

No account was created or changed by the real-page check, and no speaker or audio
playback command was sent. The shared-MA development schedule and output guards
remain active. End-user installation and receiver onboarding are separate work.
