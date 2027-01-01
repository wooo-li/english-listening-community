# Docker health probe and full Updater verification

Local Docker Desktop, 2026-12-31. Base commit 22bb0c3 includes [the original
#150 measurements](idle-updater-150.md). All projects used disposable data,
no published ports, no external container network and no playback. No NAS
or live household was involved.

## Resource measurements

Use the arm64 v5.2.0 Server image (index digest
`sha256:c751d873e6194e4370f6806c4bea6c713badc6b220ab4216515efc3740da5852`)
and the local v5.2.0 Updater image with its real launcher, worker, Docker CLI
and Compose plugin. For the two changed pairs, overlay the Server modules
read-only and build the portable worker from source with the same test
version. Run the real worker inside the Updater container. Use a private
generated project per pair, a configured Server listening on 19098, a
30-second probe interval, 5-second Docker timeout and three failures.
The two Server-only controls isolate the health check. All five projects
ran concurrently. The worker used for this timing run preceded the one-time
saved-model conversion, which was tested separately.

Sample each cgroup v2 every 200 ms for 310 seconds. CPU is the change in
`usage_usec` divided by elapsed time, with 100% equal to one core. Memory
is `memory.stat` anonymous memory in MiB, including the same small sampler
in each container. Combined peaks use sums at corresponding sample times.
They can miss short bursts. Docker daemon and host VM costs are excluded.

| Configuration | Server CPU | Updater CPU | Total CPU | Mean / peak MiB |
| --- | ---: | ---: | ---: | ---: |
| Server only, previous probe | 0.965% | — | 0.965% | 37.44 / 50.08 |
| Server only, new probe | 0.606% | — | 0.606% | 37.39 / 45.32 |
| v5.2.0 pair | 9.383% | 1.870% | 11.253% | 69.49 / 120.21 |
| #150, previous probe | 2.591% | 0.892% | 3.483% | 101.98 / 116.54 |
| #150, new probe | 1.875% | 0.797% | 2.672% | 101.30 / 109.44 |

The new probe reduced measured Server-only CPU by 37%. Across both
containers, mean CPU fell 23% from the #150 control and 76% from v5.2.0.
The new pair averaged 51.54 MiB for Server and 49.76 MiB for Updater.
The idle exchange keeps processes resident, increasing combined mean memory
by 31.81 MiB over v5.2.0. Combined mean / peak working set (current minus
inactive file) was 73.32 / 125.18, 106.68 / 121.98 and 106.27 / 114.75 MiB
respectively. These are local samples, not a NAS capacity forecast.

A separate 15-second interval run over 310 seconds gave 12.58%, 4.43%
and 3.16% for the three pairs. To isolate startup, alternate the old and
new commands against one healthy server. Discard the first pair, then
measure 20 of each via Linux wait4. Median CPU per call fell from 71.2 to
29.3 ms and median process peak RSS from 24.0 to 15.7 MiB.

## Behavior and recovery

- The probe still reads the loopback HTTP endpoint. It accepts a complete
  HTTP 200 JSON response with status ok, plus setup in wizard mode only.
  It bypasses environment proxies, follows no redirects and limits the
  response to 8 KiB. The real scheduler test failed before the first tick,
  passed after a tick with MA offline, and failed again on a stale tick.
- With a controlled endpoint, three consecutive 503 responses at 30-second
  intervals led to unhealthy after 90.69 seconds. The first good check
  restored healthy after 30.10 seconds. At 15 seconds the results were
  45.36 and 15.45 seconds. With a 2-second test interval, malformed state,
  incomplete body, disconnect and timeout each produced unhealthy and
  recovered. Suspending the actual Server process at this shorter interval
  produced unhealthy in 15.27 seconds and healthy 1.91 seconds after resume.
  Docker health status alone does not restart a container.
- In the full pair, median / maximum heartbeat spacing changed from
  5.58 / 5.63 to 15.29 / 15.35 seconds. Freeze only the test Updater.
  The authenticated API reported available at 43 seconds and unavailable
  at 46 seconds, with the Server healthy. Thawing restored availability.
  Two isolated runs took 0.883 and 0.894 seconds from submitting an update
  to observing checking. The disconnected update failed before switching
  and the original service stayed healthy. No public upgrade was attempted.
- An initial fresh start exposed an ordering race. The worker could create
  SQLite before the Server checked the household marker. Only the Server
  now initializes the database. The regression covers both exchange modes.
- Docker reported no built-in health check on the released arm64 Server
  image. Compose declares the probe explicitly. Parsed all five templates
  and verified wizard setup, custom port 18280 and legacy fallback in
  local arm64 and amd64 containers. The managed worker updates only the
  recognized previous command in its own saved v5 model after activation.
  Verified no immediate restart, the new command on normal recreation and
  the old command on a rollback image without the script. Custom checks
  remain intact. Existing manually managed Compose files need a refreshed
  template to adopt the new probe.
- Local suite ran 1,084 tests with seven skips. The Linux container passed
  115 tests including the five media tests skipped on macOS. The remaining
  two are Windows-only tests. No Windows desktop installation was performed.

## Two-minute interval follow-up

On 2026-12-31, tested both updated Compose templates against cached v5.2.1
images on Docker Desktop (Engine 29.3.1, Compose 5.1.1). Each temporary project
used isolated data, no networking, no published ports and the existing
90-second Compose readiness deadline. Checked the active Docker health
configuration and compared the first successful check's end time with the
next check's start time.

| Local project | Ready after startup | Interval after success |
| --- | ---: | ---: |
| NAS setup wizard, arm64 | 5.266 s | 120.004 s |
| Configured Compose service, amd64 | 5.492 s | 120.002 s |

Both projects were removed. Verified all five Compose templates resolve to
a 2-minute interval, a 90-second startup period and three attempts with a
5-second timeout. After startup, three consecutive failures can take roughly
six minutes to mark the service unhealthy. The scheduler, update polling and
heartbeat lease are independent of this check.

The migration test also covers a saved v5.2.1 wizard probe with a 15-second
interval. The worker changes only the saved model for a future recreation.
Existing managed installations keep their shorter interval if the engine
cannot confirm fast startup checks. Old engine and unknown-version behavior
were tested with simulated API responses. No production container was changed.
