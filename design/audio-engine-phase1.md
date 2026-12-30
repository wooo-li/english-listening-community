# Audio Engine 5.2 · Phase 1

Local model only. The existing playback path, UI, database schema and application version stay in place.
The frame clock and source mapping work without a decoder, Music Assistant or a speaker.

## Contract

- The coordinator gives Listening Core a frozen order of occurrences, an output sample rate, local session date and remaining budget in frames. Convert each confirmed round with `Occurrence.from_batch` and actual decoded frame counts keyed by URI. Keep round, track and repeat indices even when two entries use the same URI. An incomplete batch must cover the budget. If it falls short, fetch more before replacing the current resource. Set `plan_end` only when the last occurrence is known to be final.
- `cuckoocue.audio_engine.timeline` maps half-open frame ranges to source offsets. The immutable resource has optional opening and closing clips. Only the body has a linear gain envelope. Each ramp lasts up to three seconds and at most half of the available body. A one-frame body plays at unity. Clip boundaries never restart the ramp.
- `AudioSession` owns a playback generation within a single session. Match the session and player externally. Call `start` on a confirmed start or resume. Call `observe` with the exclusive output boundary, optional rendered boundary (both absolute in this resource), local aware wall time and integer monotonic nanoseconds. Never pass HTTP bytes, decode progress or the end of a prefetch buffer. Only the delta returned by observe is new listening time.
- Project `totals` against the **original** session and daily snapshots. Store the projected totals and checkpoint together. Never feed a projection back as its own baseline. Separate manual playback records history without spending the shared target. A delayed report across midnight cannot charge tomorrow's frames.
- For pause or disconnect, first deliver the last reliable observation, then call `pause`. Resume with the new generation at the same stream boundary. Seeking or skipping replaces the remaining audio without another intro. Wait for the matching start acknowledgement before saving the new cursor. On failure, pause that generation to invalidate late reports and recover the last confirmed resource. Redirects are unavailable during cues and the final fade.
- At the end of a timed body, freeze history and save the start of the fade, even across repeats and rounds. A 15-minute session records 900 seconds and resumes at 897 seconds. Completing the last occurrence takes precedence and returns no next cursor. Wait for `ended` before releasing the resource. A final cue can still be active after `completed` becomes true.
- A checkpoint is relative to the same snapshot and sample rate. For a later session the coordinator must verify the snapshot, apply the plan's restart/continue policy, and handle any rate change before supplying a cursor. Phase 1 does not write this model to the live store.

## Local verification

Run `python -m unittest discover -s tests -p 'test_audio*.py' -v` with the project interpreter.
The tests cover frame mapping, gain, cue lengths, duplicate and stale observations, pause, seek bursts, skip, interrupted loading, repeats, exact and early completion, source checkpoints and midnight.
The installed-wheel probe checks both modules outside the checkout.
No GUI or installation instructions change in this phase.
