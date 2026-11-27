# Opt-in real playback verification

`real_playback.py` runs temporary learning fixtures against a real Music Assistant
and the explicitly selected Chrome output. It requires `--allow-playback`; normal
unit tests and CI never play audio. It does not create an MQTT bridge or publish
fixture plans to HA. The production database is opened read-only, production
plans must be idle, and their full saved state is compared before/after.

Generate three original test tones locally:

```sh
python tools/make_audio_fixture.py --output test-media/fixture --seconds 10
```

Import `A.wav`, `B.wav`, `C.wav` in that order into a dedicated MA playlist. Audio
is generated mathematically, without recordings from a personal music library.
The harness accepts an existing three-clip playlist with known durations as well;
it does not assume any title, library ID or provider ID. Use 10-second clips for
all scenarios (controls require at least 5 seconds; other scenarios accept 3–60).

Run from a checkout with the project dependencies installed:

```sh
python validation/manual/real_playback.py \
  --config /path/to/private/config.json \
  --playlist-uri YOUR_PLAYLIST_URI \
  --expect-player-name Chrome \
  --scenarios all \
  --report reports/playback.json \
  --allow-playback
```

The player defaults to `player_id` in the private configuration; `--player-id`
can explicitly select another Chrome output. Its current name must contain both
Chrome and the expected substring. This harness does not support running against
a different speaker type. Configuration supplies the engine time zone and audio
paths. The production service must have been started once so its SQLite exists.
The harness validates schema without requiring write access to the production
audio/data directories; those mounts can be read-only for stronger isolation.
Only its temporary SQLite and report directory need to be writable.

For an installed container, feed the same script on stdin to its Python process
(replace `YOUR_CONTAINER` and `YOUR_PLAYLIST_URI`):

```sh
docker exec -i YOUR_CONTAINER python - \
  --config /data/config.json --playlist-uri YOUR_PLAYLIST_URI \
  --expect-player-name Chrome --scenarios all \
  --report /tmp/playback.json --allow-playback \
  < validation/manual/real_playback.py
docker exec YOUR_CONTAINER cat /tmp/playback.json
```

Scenarios can also be selected as a comma-separated list:

- `cycle`: observes each occurrence of `A A B B C C` twice, then one completion.
- `controls`: verifies pause freezes time, Resume preserves its session/budget,
  paused seek never calls MA, playing seek is confirmed, and Undo skip stays quiet.
- `eof`: seeds a paused final-track bookmark at its exact end for the first and
  final repeat; checks the playable integer start, unchanged occurrence, correct
  continuation/completion and charged tail audio.
- `budget`: initializes a temporary five-second daily target, then uses the real
  scheduler to start and stop. This fixture is not a new five-second user setting.

The selected Chrome queue is replaced and may be paused during cleanup. Volume
is temporarily set to 15 and restored if it has not been changed and the output
has not been taken over. Keep other family playback idle throughout the check.
Reports are atomically written with owner-only permissions, under the temporary
directory or the checkout's `reports/`; production data/audio directories are
rejected as report destinations. Reports contain diagnostics and remain local.

The harness verifies software state and stream progress, not independent acoustic
audibility. Separately inspect MA/service logs for streaming or decode failures
and have a person confirm the sound. Device-specific output and real next-day
operation need their own acceptance; no such result is implied by a passing unit
suite or by generated tones.
