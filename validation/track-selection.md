# Choosing a track from plan details

Local verification on 2026-12-31 used an isolated database and simulated output. No household device or production data was involved.

- In the control page, resumed chapter 6 after 12 seconds of listening, chose chapter 10 while playing, paused, then selected chapter 6 again. Chapter 10 showed playback at 0:03. The daily counter ended at 0:16 with 14:44 left of 15 minutes.
- In a separate paused run, selected chapter 11, refreshed and returned to chapter 6. Both starts showed 0:00, with 12 seconds heard and 14:48 left. Selecting tracks did not start playback.
- Ran 336 backend and audio tests in an offline Linux container with FFmpeg and FFprobe. Coverage included repeat and round boundaries, pinned order, stale lists, a date change, output ownership, queue preparation failure, session accounting and virtual stream replacement.
- Ran 762 Playwright checks across the standalone control page, shared plan card and translations in Chrome and Firefox, including desktop, narrow mobile and dark layouts. Additional captures at 320, 390 and 1100 CSS pixels checked both languages.
- Reviewed the Chinese and English control, track picker and audio phase screenshots. Checked both READMEs, household guides and architecture notes. Installation steps are unchanged.

The simulated output verifies control and accounting behavior. Physical speaker handoff latency and audible transitions were outside this check.
