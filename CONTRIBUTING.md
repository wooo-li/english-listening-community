# Contributing

Start with the [standalone architecture](docs/v2-architecture.md) and
[development workflow](docs/development.md). Development and ordinary tests should
work without access to a maintainer's accounts, NAS, audio library or speaker.

## Changes and pull requests

1. Discuss changes to scheduling semantics, persistent state or supported services
   in an issue before a large implementation.
2. Use a feature branch. Keep a pull request focused on one behavior or deployment
   concern, with commits that explain the final result.
3. Explain the concrete problem, resulting behavior, relevant tests and any migration
   or compatibility implications. Use the repository PR template when available.
4. Run `python tools/check_public_sources.py` and
   `python -m unittest discover -s tests -v`. For card or Library UI changes,
   also run the browser checks described in the development guide.
5. Update configuration examples and documentation when their behavior changes.

Keep code readable and use the existing Python/JavaScript style. Add regression
tests for meaningful state, transport or compatibility changes. Do not add tests
that only restate a trivial implementation or repeatedly run live-device tests as
part of normal CI.

## Compatibility expectations

- Preserve the distinction between learning progress, daily targets and sessions.
- Do not silently reset a playlist, learning cursor or listening-time budget.
- Saving a plan remains revision-checked and atomic for that plan. Concurrent
  edits should produce a visible conflict rather than overwrite another client.
- Keep request IDs and acknowledgements reliable between the web UI, HTTP API and playback engine.
- For changes to the legacy HA integration, an absent `mqtt.instance_id` preserves legacy MQTT/HA identities. Adding or
  changing an instance ID is an explicit migration, not an automatic cleanup.
- Deploy one writer per SQLite database. Do not introduce multiple service replicas
  against the same database without a separate design.
- A change of default timezone must not silently change an existing installation's
  schedule. Keep deployment timezone explicit.

Include tests for old configuration loading and saved state when changing schemas.
Do not rewrite historical migrations or replace a database with a fixture to make
a test pass.

## Privacy and sample data

Never commit real credentials, active configuration, token/session stores, database
files, personal paths, private network topology, speaker IDs, household audio,
raw logs or private operational backups. Use reserved `.example` hostnames and
obvious placeholders in documentation. Keep fixture IDs synthetic.

Before submitting, inspect `git diff --cached` and use a private/no-reply commit
identity if desired. Do not use somebody else's recordings or sample files without
the necessary permission and attribution. The generated audio fixtures exist to
avoid requiring a private or copyrighted music collection.

For a bug report, provide the service version/revision, runtime, relevant component
versions, expected behavior, steps and a redacted error. Do not attach an entire
database or authentication log. See [SECURITY.md](SECURITY.md) for sensitive reports.

## License

Unless explicitly stated otherwise, contributions intentionally submitted for
inclusion as project-owned source are offered under [Apache-2.0](LICENSE),
including its contributor patent-license terms. The complete application combined
with Mutagen is distributed under [GNU GPL version 3](COPYING) conditions, as
explained in [LICENSING.md](LICENSING.md). Submitting an Apache-2.0 contribution
allows its inclusion in that GPLv3-compatible combination; it does not relicense
third-party code or grant rights to unrelated patents.

Preserve third-party notices and identify the source/license of material you add.
Check compatibility with both the original-source grant and the combined
application's distribution conditions before adding dependencies or copied code.
This contribution workflow does not require a separate CLA. The maintainer does
not require contributors to publish their real names or personal email addresses.
