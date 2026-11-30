# Interface language

## Standalone 2.1

The control page, Library and receiver default to the browser language. Each browser can choose English or Simplified Chinese and remembers its selection locally. User-entered plan names, track titles and device names keep their original text. The [household guide](../USER_GUIDE.en.md#interface-language) shows where to change the language.

## Legacy Home Assistant dashboard

The remaining sections describe the older dashboard integration and its Library handoff.

The legacy dashboard follows the current Home Assistant user's language. It supports
English and Simplified Chinese without an independent language selector, edit
field or server configuration. This applies to plan overview/edit controls and the
Library workflow. The browser and native HA app use the same UI contract.

## Language source and fallback

HA cards obtain the language from `hass.language`, including updates to the same
card when the user changes HA's interface language. Supported Chinese locales map
to the Simplified Chinese presentation; English and unsupported languages use the
English presentation. Locale selection does not use the operating system's language
as another preference and does not write a language setting to local storage.

The language is per HA user/client. Shared plans, revisions, progress, daily
budgets and active sessions have no language field. Different users can view the
same service state in different languages without changing one another's plans.
Plan names, playlist/track names, device names, filenames, protocols and provider
identifiers are content and are not translated. Configured HA navigation titles
remain the dashboard administrator's labels.

This also applies to a default title such as `Library`: a configured view name is
user content even when it matches an application term. Do not infer a translation
key from its text or rewrite native HA navigation. The Library page's own built-in
heading can still be localized independently of that configured tab name.

Display-language changes must not change the configured schedule timezone or
24-hour time-entry contract. Numeric and duration values retain their meaning;
for example, **Plays per track = 2** means two total plays, not an initial play plus
two repetitions.

## Preserve interaction state

Translate existing text/attributes in place. A language update must not recreate
an editor, select a different device or playlist, reset local edits, move focus,
clear a range preview or replace file input elements. It must not reload the page,
restart playback, clear progress or send a plan/player command.

Pending work remains associated with its original request or job ID. A save
acknowledgement, timeout, error, upload completion or import retry arriving after a
language change displays in the current language. A language update is not an
acknowledgement and cannot turn a failed or pending operation into success.

Translate app-owned labels, actions, status/results, validation messages,
destructive confirmations, empty/loading states and accessible names. Preserve
the established button state table and confirmation flow. **Undo skip** still does
not start playback; **Save** still switches a changed output immediately; **Pause**
still freezes the listening budget. English-only third-party diagnostics remain
available as the fallback rather than being guessed from arbitrary text.

## Library origin and login handoff

HA and the Library can have different origins, so HA storage is not a way to
inherit language. The HA entry supplies a supported `language` query value for
first paint. Without a valid hint the Library starts in English; it does not guess
from `navigator.language` or create a persistent language preference.

After authentication, the Library obtains its configured HA URL from the service
context. A page opened by HA requests current language from its opener and accepts
updates only when `event.origin` exactly matches that HA origin and `event.source`
is the opener. The opener sends only a normalized supported locale and targets the
exact Library origin. Wrong-origin and wrong-window messages must be ignored.
Language can be refreshed when the Library regains focus without polling or
reloading its upload form. The handoff contains no credential, media or plan data.

OAuth redirects retain a valid supported language hint so sign-in does not discard
it. OAuth authentication/state checks remain unchanged; the locale is presentation
metadata, not proof of identity. A Library window that loses its opener can retain
its last valid language, but it cannot promise ongoing synchronization to a closed
or reloaded HA page. Some app/browser handoffs also remove the opener relationship;
the initial URL hint still applies. Reopen the Library from the current HA page to
establish a new handoff when that relationship is lost.

## Service messages and compatibility

The service retains existing English message fields and internal enums/action IDs.
It adds message descriptors containing a stable code, parameters, English fallback
and known Simplified Chinese presentation. Each UI selects the presentation for
its language. A shared MQTT payload or HTTP response does not set a global locale.
Unknown messages retain their original text; template parameters are rendered as
text, not HTML.

New service-owned failures and operation results need a stable descriptor and both
language presentations. UI-owned phrases belong in their client dictionary; never
branch business logic on localized text. Keep old English fields usable by older
cards/API clients and keep descriptors additive so this change requires no plan
state migration. Packaging and deployment must install the matching card, Library
and backend message support rather than updating a mockup only.

## Verification

Use real UI modules with credential-free HA/service fixtures. Cover both supported
languages, unsupported-language fallback, language updates during editing and
pending operations, and unchanged names/IDs. Verify the origin/source checks and
login round-trip for Library handoff. Exercise selected files, reordered import
tracks, upload progress and retry state without losing the original objects.
Check desktop/mobile layout and accessible labels in both languages.

For deployment, preserve a private baseline of configuration/progress/budgets,
install the exact accepted source revision and matching HA card resource, run
backend tests inside the candidate NAS runtime, and verify actual HA language
updates and Library launch. Compare state before/after to establish that the
presentation change did not alter a plan. Health alone does not prove these paths
or human audio acceptance.
