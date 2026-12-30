# Audio Engine 5.2 · Phase 2

This is an isolated synchronous renderer for the [Phase 1 timeline](audio-engine-phase1.md).
No playback adapter, HTTP endpoint, installer, database, GUI or version has changed.

## Read contract

1. Bind opaque source IDs to trusted local files in a Renderer for one snapshot. Resolve
   those files through the application's approved media root before binding. Never pass a
   request path to the decoder. This module has no network access requirement.
2. Use `Renderer.frames(id)` off the event loop to build the occurrence lengths. Each
   initial scan reads the packet metadata of the entire compressed file once. Source changes
   invalidate the snapshot, including cached pages. Rebuild with a new Renderer on a file
   change. A missing tool, unsupported format, short read or timeout raises DecodeError.
3. Iterate `chunks(timeline, start, stop)` on a worker thread. Positions are half-open
   PCM frames at 44,100 Hz, stereo signed 16-bit little-endian. Each block is at most
   one second. Stop iterating on cancellation. A running decoder may still finish its
   current block. Check the active generation before forwarding each block.
4. Reuse the renderer for seeks, skips and different fade points. Retain raw pages only,
   applying gain at the destination position after slicing. Neither reads nor prefetch
   affect listening history. A future adapter must supply confirmed output separately.

## Decoder and limits

- Ordinary FFmpeg time-based seeking differed from sequential decoding at second 121 in
  both long fixtures. FFprobe provides contiguous packet offsets, encoder delay and end
  padding. Start up to 16 packets early for the MP3 bit reservoir, align the resampler's
  phase, trim the leading context and keep right-hand context through resampling.
- Non-44.1 kHz inputs also require a short tail measurement. A 48 kHz mono fixture
  produced 5,487,084 output frames where the calculated ceiling was 5,487,085.
- Per renderer, keep at most 48 one-second raw pages (8,467,200 bytes) and 8 MiB of
  packed index offsets, both with least-recently-used eviction. Index scans stop at one
  million packets per file. In-flight reads, Python objects, the current probe and child
  processes consume additional memory. Concurrent requests share one decoder slot.
- Only contiguous, constant sample-rate mono/stereo MP3 is targeted. Other formats and
  unsupported layouts require the existing path before playback starts. The server
  container already has FFmpeg and FFprobe. Availability and packaging on native
  installs remain to be verified before enabling the engine. No additional Python
  decoder library is required.

## Local acceptance

Run `python -m unittest discover -s tests -p 'test_audio*.py' -v`. The four real MP3
tests require FFprobe and FFmpeg with libmp3lame. They use the packaged prompts and
disposable fixtures. No sound output is opened.

Additional local measurements used the cached arm64 server image, offline, with
two approximately 930-second English speech MP3s. Packet indexing took about 0.30 s
for both. Across 40 jumps the median time to the first 100 ms of rendered data was
55.5 ms and p95 was 57.0 ms. A skip took 54.8 ms, a repeated read 3.9 ms.
These are warm-index render times, excluding HTTP, MA queues and physical speakers.

Reading all 900 seconds as fast as possible yielded 158,760,000 PCM bytes in 46.9 s
with 50.2 CPU seconds across Python and child processes. At 300, 600 and 900 seconds
the page cache stayed at 8,467,200 bytes, the packed indices at 568,944 bytes.
Python peak RSS was 32.62 MiB. The container memory peak including child processes
and temporary fixture storage was about 66.6 MiB. History remained at zero.
This is a throughput check, not a measurement of continuous real-time CPU usage.
