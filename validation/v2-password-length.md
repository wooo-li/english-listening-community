# 2.0.0.dev3 password minimum verification

Date: 2026-11-12. Local household account passwords now accept 8–128 characters;
exactly 8 is valid. Login and first-account HTML constraints, English/Chinese
hints, backend validation and message descriptors use the same minimum. Existing
account hashes and sessions need no migration or reset.

- All 301 backend tests passed locally and in the actual NAS candidate runtime.
  NAS tests used an isolated `--network none` container with no production state.
- Three focused HTTP cases prove that 7 characters are rejected before hashing,
  exactly 8 can create an account then sign out/in with protected access, and
  preexisting 12-character/longer scrypt accounts continue authenticating.
- The new browser boundary case passed in desktop light, mobile light and desktop
  dark: 7 cannot submit, exactly 8 can submit signup/login, and Chinese copy says 8.
- The deployed NAS form also rejects 7, accepts 8 and shows the Chinese 8-character
  hint; this real-page check submits no household account request.
- Development deployment retains its existing private state and account/config;
  a pre-upgrade SQLite/config backup is kept privately. Stable 1.0 is unchanged.

No real household account is created or changed by the boundary tests and no
speaker playback commands are sent. The prior language-switching record remains
historical evidence for 2.0.0.dev2.
