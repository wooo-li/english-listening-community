# Development and verification

Use Python 3.13 or 3.14 and Node.js 24+. Work from any source checkout. The normal
test suite uses synthetic IDs, temporary files and fake/local service endpoints;
it does not need a household account or start a real player.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python -m pip install --no-deps -e .
python -m pip check
python tools/check_public_sources.py
python -m unittest discover -s tests -v
npm ci
npx playwright install chromium firefox
npm run test:ui
```

On a Linux CI runner, Playwright may require its documented browser system
dependencies; the repository workflow installs those for its runner. Test files
under `tests/ui` exercise the standalone controls, Library and receiver. Compatibility tests also load the shared plan card with simulated HA state/services. This
verifies browser interactions and layout, not a live HA server or audio stream.
Do not replace it with tests that render a duplicate implementation of the UI.

For work on `develop/5.0`, see the [5.0 architecture and refactoring roadmap](architecture-v5.md).

## Which GitHub checks run

**Temporary 5.x pause.** During bug fixing, pushes to `develop/5.0` and branches created from it, and pull requests into `develop/5.0`, skip automatic CI and native previews. Update older feature branches from `develop/5.0` to pick up the new triggers. Run the affected tests locally and record results in each PR. For a manual run of the regular suites, use `gh workflow run ci.yml --ref develop/5.0`.

Before qualifying a 5.x release candidate, restore unfiltered `push` and `pull_request` in [CI](../.github/workflows/ci.yml) and the `pull_request` trigger for `develop/5.0` in [Native preview](../.github/workflows/native-preview.yml). Verify both workflows on the release candidate before merging to `main`. Native preview is only present on the development branch, so do not rely on a manual dispatch from the default branch. Remove this temporary note when resuming automatic checks.

On 3.x, every push and pull request checks public sources, local documentation links and the assembled GitHub Pages site. Changes limited to documentation or `site/` skip the Python, container, browser and Windows installer suites. The required PR check verifies those skips. After a merge to `main`, changes to the homepage or its published assets also trigger Pages deployment.

For mixed changes, CI runs the union of the suites selected by [the path rules](../tools/ci_changes.py). Changes to shipped UI assets, the main CI workflow or its selector run all four suites. Release tags and manual CI runs also select all four. Pull requests use all changes since the branch diverged from its base.

## Desktop browser acceptance

Verify user-facing browser changes in Google Chrome, Arc and Firefox. Record each
browser version and result separately. Run the automated UI regressions and check
the affected workflow in the installed browsers, including Arc on macOS.

For playlist navigation, start on the local control page. Click Library and open
a playlist. Use the browser's Back button twice, then Forward twice. Verify the
list, home page, list and original playlist detail in that order, in the same tab.
Check both the playlist URI and displayed title on the final step.

## 2.1 playlist management

Create a feature branch from `main` and open pull requests against `main`. See the [design and API contract](design/playlist-management-v2.1.md).
Run `python -m unittest tests.test_library` and
`npx playwright test playlist-manager` for focused checks, then the full backend
and relevant standalone UI regressions. Use an isolated MA instance with synthetic
audio for real provider validation; never point a mutation smoke test at a shared
household server. No NAS upgrade is part of this local development stage.

## Standalone controls

See [standalone development](v2-standalone-development.md). Tests in
`test_local_auth.py`, `test_standalone_core.py` and
`test_standalone_app.py` check independent login, GUI-controlled scheduling,
legacy configuration migration and HTTP composition without HA/MQTT. Fake-clock
cases verify that enabled plans run at due time and disabled plans do not. The browser
suite also exercises the real shared card through standalone HTTP translation.
The test-only receiver harness lives in `tools/v2-feasibility/web-receiver`.

`home-assistant/www/english-listening-plan-card.js` is the card source of truth.
After changing it, copy the same bytes into `listening/static/plan-card.js` for
standalone packaging; `test_standalone_app.py` checks their identity. Artifact
checks also require all packaged UI assets and exclude installed/generated SDK code.

## Native application development

Create `local/config.json` from `app-config.example.json`; the `local/` directory
is ignored by Git. Replace every connection/ID placeholder and set `audio_root`
and `data_dir` to native paths. For example, `../audio` and `./state` resolve to
the checkout's audio directory and private local state directory respectively.
Relative paths are based on the JSON's directory, not the shell's working directory.

```sh
mkdir -p local audio
cp app-config.example.json local/config.json
chmod 700 local
chmod 600 local/config.json
```

For native development, make the port in `public_url` match the JSON listener `port` (for example, both 8098). Docker normally supplies the external port mapping. Edit the private file before validating or starting it:

```sh
python -m listening --config local/config.json --check
python -m listening --config local/config.json
```

`--check` validates without connecting. Running the application connects to the
configured services and enables its scheduler; use a separate development database
and identities instead of a production configuration. Set explicit URLs and a
distinct MQTT `instance_id` when sharing a broker. Do not run two writers against
one SQLite database.

## Test layers

| Layer | Verifies | Does not establish |
| --- | --- | --- |
| Python unit/local HTTP tests | Engine, state, auth, import, MQTT and config contracts | Real MA/player behavior |
| Real-card browser tests | Rendering, state/actions, editing and range interactions | Live HA integration or audible output |
| Setup/Compose checks | Generated artifacts, schema, mounts and Compose structure | Credentials, DNS or speaker availability |
| Manual integration | Actual installed engine, MA queue, accounting and controls | Independent acoustic quality by itself |
| Human listening | Audible output and perceived defects on the chosen device | Every device/provider or long-term reliability |

Per-plan output changes need regression coverage for stable player IDs, legacy
plan/session migration, immediate output transfer on Save, correct
queue/seek/pause/recovery targets and per-device availability/volume. Playing
transfers must stop the old output first and retain position, occurrence and
remaining budget; paused transfers must stay silent. Cover failed target preflight,
unconfirmed stop/start, restart recovery, delayed-volume rejection and edits to a
different inactive plan. Ordinary learning/timing edits still use the next-session
snapshot, and confirmed playlist reset retains its separate destructive semantics.
Browser checks should cover the same
read-only/edit field position, one initial device-catalog request, manual Refresh
without losing a draft, offline/missing selection retention, save/cancel and plan
independence. Existing progress/status polling must not turn into catalog polling.

UI language changes need both English and Simplified Chinese coverage using the
standalone controls and Library. Change the browser language preference during an open
edit, a seek preview, a pending acknowledgement and a selected-file/upload/import
flow. The language update must preserve values, object/DOM identity where required,
focus, pending request IDs and playback state without sending an extra save or
player command. Check mobile layouts in both languages, accessible labels,
destructive confirmations, validation failures and asynchronous result text.

For the legacy HA dashboard only, test its Library handoff with different origins: valid initial language, direct
access fallback, login round-trip, trusted opener updates, a wrong origin and a
wrong source window. Only the configured HA origin and opener may update it.
Unsupported languages must use English. Message descriptors are additive: existing
English fields, action codes, enums and stored plan data must remain compatible.
Do not infer a language by matching a translated state label. Translation changes
must preserve placeholders and leave resource names as content; unknown external
errors retain their original text. See [UI language](design/ui-language.md).

Use [validation](../validation/README.md) to distinguish completed evidence from
pending acceptance. A process healthcheck and a matching image/module hash are
useful checks, not substitutes for the other layers.

## Generated audio and manual acceptance

Generate three short, distinct synthetic WAV files without downloading music:

```sh
python tools/make_audio_fixture.py --output test-media/fixture --seconds 10
```

Import A/B/C through the normal Library workflow and record the resulting MA
playlist URI privately. Generated files stay ignored; the generator is versioned.
The tones make occurrence order distinguishable and do not assess spoken-English
quality. Normal CI must not discover or run the real-playback harness.

The [manual harness](../validation/manual/real_playback.py) requires an explicit
`--allow-playback`, the configured output and a prepared three-clip playlist. Run
it only with somebody monitoring that player and no unrelated playback/session.
For a deployed container, from the source checkout on its Docker host:

```sh
docker compose exec -T listening-service python - --config /data/config.json --playlist-uri YOUR_PLAYLIST_URI --allow-playback --expect-player-name Chrome --report /tmp/verification.json --scenarios all < validation/manual/real_playback.py
docker compose exec -T listening-service cat /tmp/verification.json
```

Replace `YOUR_PLAYLIST_URI` with the actual fixture URI and the player-name check
with a substring of the intended Chrome output's name. This harness requires a
Chrome player; another speaker/provider needs a separate acceptance procedure.
The configuration's player ID is used unless explicitly overridden. The harness
uses temporary SQLite rather than production plan writes and refuses
known-active production sessions. It can replace the selected queue and temporarily
adjust volume. Inspect its `--help` and monitor it before running against any
real output. Do not treat it as a read-only diagnostic.

Separately compare production saved configuration/progress before/after, inspect
MA/service logs, and verify household sign-in and playback through the standalone control page. Exercise HA/MQTT only for a change to the legacy integration.
Use a disposable test plan/configuration with a clear restoration procedure for
that production-path check. Never publish raw databases or private connection
details as test artifacts.

## Review and releases

See [CONTRIBUTING.md](../CONTRIBUTING.md) for change expectations. Config/schema,
namespace and playback changes need compatibility/regression tests. Use the
same source revision for local checks and the candidate NAS image. Record exact
component versions and distinguish Python-runtime tests from browser/manual tests.
An update should identify its revision rather than overwrite an ambiguous image
tag and claim that every deployment has been tested.

Mutagen remains a direct runtime dependency. Project-owned source is contributed
under Apache-2.0, and the complete application combined with Mutagen is distributed
under GPLv3 conditions. Review [LICENSING.md](../LICENSING.md) when changing the
package contents, dependency graph, build recipe or release format. The package's
Apache-2.0 metadata describes its project-owned files, not all installed components.

Stable releases publish versioned GHCR images, installers and per-architecture
source materials. Follow the [release procedure](RELEASING.md). Image publication requires an artifact-specific review and a
corresponding-source delivery plan covering the actual GPL-covered combination,
required build/install inputs and bundled components. A generic upstream link is
not a substitute for that preparation. Keep license texts and notices in the
source distribution, wheel and container build; see
[third-party notices](../THIRD_PARTY_NOTICES.md).


## Standalone locale implementation

`listening/static/locale.js` owns browser preference, fallback and same-origin
storage/languagechange subscriptions. The standalone shell imports it directly;
the Library loads it only after local authentication mode is known, preserving
HA's existing locale protocol. Translate system copy through catalogs/descriptors,
never by scanning or replacing user resource names. The language picker must not
reload the page, send plan/playback commands or reconstruct draft/upload inputs.
Browser cases in `standalone-ui.spec.js` and `library-local-locale.spec.js` cover
those invariants, including other-tab changes and blocked storage.
