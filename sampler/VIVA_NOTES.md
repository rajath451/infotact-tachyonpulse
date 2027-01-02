# Final Viva Notes (Member 1: Python Sampler)

## 1. My module in 30 seconds
My sampler attaches to a running Python 3.15 process by PID, captures its
thread and asyncio stacks, and outputs them as JSON, folded text or NDJSON.
It never edits or restarts the target (FR-01, NFR-02). It also takes
one-shot hang dumps when a health check times out (FR-08).

## 2. PEP 799: the profiling package and Tachyon
- Python 3.15 adds a `profiling` package that organizes profiling tools.
- `profiling.sampling` is Tachyon, a statistical sampling profiler.
- `profiling.tracing` is the deterministic profiler (the old cProfile family).
- Tachyon commands: `run`, `attach`, `dump`, `replay`.
- Statistical means it reads the call stack at regular intervals instead of
  hooking every call. Functions that take more time appear in more samples.
- It observes from outside the process, so the target needs no code changes.
- Results are estimates from sample counts, not exact timings.

## 3. PEP 831: frame pointers by default
- From Python 3.15, CPython is built with `-fno-omit-frame-pointer` and
  `-mno-omit-leaf-frame-pointer` by default. Opt out: `--without-frame-pointers`.
- A frame pointer chain lets perf, debuggers and eBPF tools walk the full
  stack, including C code, without extra debug data.
- The flags are passed on to C extensions built against this Python.
- How it relates to my work (be careful here): Tachyon reads Python's own
  frame data from interpreter memory. PEP 831 mainly helps system-level tools
  such as perf and eBPF see a complete mixed Python and C stack. They
  complement each other, I should not say Tachyon depends on frame pointers.

## 4. How PID attachment works
- I run `python -m profiling.sampling attach <pid>` as a subprocess.
- Tachyon reads the target's memory from outside. Nothing is injected.
- It needs permission. On Linux, Yama `ptrace_scope` decides who may inspect:
  0 = same user, 1 = child processes only, 2 = admin only, 3 = disabled.
- `permissions.py` checks process exists, same user, ptrace_scope and
  /proc/<pid>/mem access first, so the user gets a clear error.
- Liveness check uses `os.kill(pid, 0)`. Signal 0 only tests existence and
  does not touch the process.

## 4b. attach vs dump
- attach samples repeatedly for a duration (for flamegraphs).
- dump reads the stack once and exits (for hung processes).
- Without `--blocking`, dump can occasionally return a torn (inconsistent)
  stack. My async walker handles this.

## 5. Sampling modes
- wall: real clock time including waiting (finds time.sleep and I/O waits)
- cpu: only while on the CPU
- gil: only threads holding the GIL
- exception: only threads handling an exception
- `-a` captures all threads, otherwise only the main thread.
- Default frequency is 1 kHz (1000 samples per second).

## 6. Async-aware stacks (FR-03)
- `--async-aware` reconstructs asyncio task await chains across await
  boundaries, not just OS thread stacks.
- `--async-mode running` shows only the task currently executing, `all` also
  shows suspended tasks (dump uses all by default).
- formatter.py tags each stack as thread or task. async_walker.py splits
  chains, collapses deep recursion and drops broken frames.
- `blocker_candidates` lists threads running the asyncio loop whose current
  frame is user code instead of selectors/asyncio. It is a lead to investigate,
  not proof. Proof comes from Member 2's sys.monitoring detector.

## 7. Hung process snapshots (FR-08)
- health_monitor.py polls the health URL. After N consecutive failures
  (default 2) it triggers a dump. A cooldown stops repeated dumps.
- hang_dumper.py saves a JSON record with thread and coroutine stacks.
  If the async dump fails it falls back to threads only and records a warning.
- Files are written to a temp name then renamed, so a crash never leaves
  half-written JSON.
- hang_formatter.py converts the raw text into structured JSON with per-thread
  frames and a `stuck_at` summary for the dashboard viewer.

## 8. Fault tolerance and privacy
- safe_attach.py never raises. It returns ok, target_exited,
  permission_denied or failed, and retries temporary errors (NFR-03).
- Permission errors are not retried because retrying will not fix them.
- Only call frames are stored. No request payloads or environment variables.
  Source lines are dropped by default (NFR-05).

## 9. Pipeline into the aggregator
- Folded format: `frame_a;frame_b;frame_c 12` means this call path was seen
  12 times. Count is after the last space.
- serializer.py makes folded text or NDJSON batches plus window_end markers
  for 2 second windows. batch_buffer.py flushes without blocking the sampler.

## 10. Likely questions and short answers
Q: Why not cProfile?
A: It is deterministic, hooks every call, and the project document cites 50%+
   overhead plus code changes or restarts. Sampling from outside avoids both.
Q: Why does time.sleep show in wall mode but not cpu mode?
A: A sleeping thread is off the CPU. Wall mode counts waiting time.
Q: Why a subprocess instead of importing the module?
A: Clear separation, the target is never touched, and a Tachyon failure
   cannot crash my collector.
Q: How is sys.monitoring different from Tachyon?
A: sys.monitoring runs inside the target and detects events (Member 2's
   blocker detector). Tachyon observes from outside.
Q: What if the target exits during sampling?
A: safe_attach returns target_exited and the streamer stops cleanly.
Q: Did you measure the under 2% overhead?
A: The Team Lead runs the wrk/locust benchmark. I measured only my
   serialization cost with benchmark.py on synthetic data.
Q: What is tested and what is not?
A: Logic is covered by unit tests using sample data and mocks. <state your
   real live-test status here, honestly>.
Q: What would you improve?
A: The streamer re-attaches every 2 second window, which can leave short gaps.
   A better design runs Tachyon once and reads its output continuously.