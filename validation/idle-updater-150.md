# Container updater idle checks · #150

Local comparison on 2026-12-31. Baseline v5.2.0 at cf75580. The second run
used the same local image with the changed modules mounted read-only and
the matching working-tree worker. No release, registry or household was used.

## Protocol

Only the idle check sends `--idle-wait`. The Server commits its heartbeat once,
then checks for a runnable job once per second for at most 15 seconds, without
holding a transaction across sleeps. The Updater version is written only on
change. The launcher, progress reports, download heartbeats, backup, switch,
recovery and status calls still use immediate exchanges. The native service
continues to stage on demand.

Only an explicit idle timeout reply skips the outer sleep. The Docker command
has a 25 second timeout on this path, with 10 seconds beyond the wait for
process startup and transport. All other exchanges retain 15 seconds. A
disconnected wait cannot renew its own lease. The existing 45 second stale
threshold still applies. Older callers omit the flag. Older servers ignore it,
receive the same JSON as before and retain the old retry cadence.

## Local comparison

Use two disposable, identically configured Docker Desktop arm64 projects, with
no external network, playback or Docker health probe. Run the paired worker's
idle loop from the Mac using Docker Compose. Sample Linux cgroup v2 CPU and
anonymous memory every 100 ms for 305 seconds, including the same in-container
observer in both runs. Aggregate CPU in one-second buckets with one logical
core equal to 100%. Sample Mac worker and CLI process RSS separately every
200 ms for 60 seconds. Summed RSS may include shared pages. Do not add it to
the Linux figures or directly compare this CPU scale with NAS host percentages.

After each idle run, submit five authenticated upgrade requests to the local
test service at 0.3, 1.4, 2.5, 3.6 and 4.7 seconds into a cycle. Measure from
the POST to worker entry into install. Replace the installer with a timestamp
and terminal result for this timing test. This excludes downloads and restarts.

| Metric | v5.2.0 | Bounded wait |
| --- | ---: | ---: |
| Idle CLI invocations / heartbeat refreshes | 55 | 20 |
| Server container CPU seconds | 28.98 | 8.04 |
| Mean CPU, one core | 9.50% | 2.64% |
| P95 CPU, one-second buckets | 46.17% | 21.81% |
| Mean / peak anonymous memory | 44.0 / 70.7 MiB | 57.5 / 57.6 MiB |
| Mac test worker and CLI mean / peak RSS | 62.0 / 112.4 MiB | 109.6 / 110.8 MiB |
| Median / maximum heartbeat gap | 5.57 / 5.60 s | 15.33 / 15.37 s |
| Mean / slowest pickup | 3.28 / 5.49 s | 0.50 / 0.72 s |

The five pickup measurements were 5.485, 4.403, 3.268, 2.151 and 1.072 seconds
before and 0.718, 0.588, 0.485, 0.398 and 0.301 seconds after. These samples
cover different arrival times, not a worst-case latency guarantee. Peak
memory decreased slightly but average memory increased on both sides because
the command and its child stay resident while waiting.

## Recovery checks

- In a disposable arm64 project, stop sending heartbeats. The authenticated
  status API showed online after 43 seconds and offline after 46 seconds.
  A normal exchange restored availability. A queued request remained readable
  after the first reader exited before reporting a result.
- Start the v5.2.0 portable worker, then the test worker, against the changed
  server. Observed gaps were 5.36 / 5.37 seconds and 15.35 / 15.35 seconds.
  The new worker also queried the old server without blocking or spinning.
- On local arm64 and amd64 containers, use the actual v5.2.0 payload and
  temporary test keys, synthetic offers and local image mappings. Stage the
  patched modules with a test-only 5.2.1 identifier. Submit twice and check
  that both responses refer to one job. Verify the backup, write fence and
  launcher handoff. Break the target's executable search path to force startup
  failure. Confirm automatic recovery to 5.2.0, re-stage the pruned test worker,
  retry successfully and restart. Both targets retained the test account,
  Plan 3 settings, 7 seconds played, 1,793 remaining, history and audio sentinel.
  These checks exercise real services with a local launch adapter and a test
  update journal. They do not perform a public pull or a physical NAS upgrade.

Before rollout, compare on the same NAS under matching load, including total
Updater memory and ordinary health checks. The local figures isolate polling
cost and cannot establish the NAS CPU target or memory headroom.
