# TachyonPulse Sampler (Track A, Member 1)

External sampler for live Python 3.15 services. It attaches to a running
process by PID using Tachyon (`profiling.sampling`) with zero target code
changes and no restart (FR-01, NFR-02).

## Requirements
- Python 3.15 on the machine that runs the sampler
- Linux for attaching (permission checks use `/proc` and Yama `ptrace_scope`)
- Unit tests run on any OS and do not need Python 3.15

## Quick start
```
python3.15 -m sampler.cli --pid 1234
python3.15 -m sampler.cli --pid 1234 --freq 500 --duration 5 --mode cpu -a
python3.15 -m sampler.cli --pid 1234 --async-aware --format folded
python3.15 -m sampler.dumper --pid 1234 --async-aware
python3.15 -m sampler.health_monitor --pid 1234 --url http://localhost:8000/health
```
If you get a permission error, run with sudo or see "Permissions" below.

## CLI options (`cli.py`)
| Option | Default | Meaning |
|--------|---------|---------|
| `--pid` | required | Target process ID |
| `--freq` | 1000 | Sampling frequency in Hz |
| `--duration` | 10 | Seconds to sample |
| `--mode` | wall | wall, cpu, gil or exception |
| `-a`, `--all-threads` | off | Capture all OS threads |
| `--async-aware` | off | Reconstruct asyncio await chains |
| `--async-mode` | running | running or all (with --async-aware) |
| `--format` | json | json, folded or ndjson |

Modes: wall counts real time including waiting (use it to find
`time.sleep`), cpu counts only time on the CPU, gil counts threads holding
the GIL, exception counts threads handling an exception.

## Modules
Core (FR-01, FR-02, FR-03)
- `cli.py`: command-line entry point
- `permissions.py`: checks ptrace_scope, same user and memory read before attaching
- `attacher.py`: runs Tachyon attach as a subprocess and returns folded stacks
- `modes.py`: sampling modes and async flags
- `safe_attach.py`: wrapper that never raises, with retries (NFR-03)

Formatting and output
- `formatter.py`: folded stacks to records, tagged thread or task
- `serializer.py`: folded text and NDJSON batches for the aggregator
- `folded_serializer.py`: compact `(stack, count)` tuples and arrays for Rust
- `snapshot_modes.py`: normalizes frames so Commit A and Commit B can be compared
- `batch_buffer.py`: non-blocking buffer that flushes on a fixed cadence
- `streamer.py`: continuous sampling in 2 second windows (FR-06)
- `config.py`: one place for defaults, validation and env overrides

Hung process snapshots (FR-08)
- `dumper.py`: one-shot stack snapshot, no sampling loop
- `health_monitor.py`: polls a health URL and triggers a dump on timeouts
- `hang_dumper.py`: saves the dump as JSON, async-aware with a threads-only fallback
- `hang_formatter.py`: turns the raw dump into structured JSON
- `async_walker.py`: await chains, recursion collapse, torn stacks, blocker candidates
- `async_profiler.py`: async stack profiler that emits schema-compliant folded-stack samples
- `blocker_detector.py`: event-loop blocker detector (FR-04, Member 2)
- `blocker_hook.py`: sys.monitoring hooks used by the blocker detector

Demo and benchmarks
- `demo_check.py`: Gate 1 check that a blocking call is pinpointed
- `benchmark.py`: serialization benchmark on synthetic data

## Output formats
- json: `{pid, mode, freq_hz, timestamp, summary, samples:[{stack, frames, count, kind}]}`
- folded: one `a;b;c 12` line per stack (input for the Rust aggregator)
- ndjson: `{"type":"batch",...}` lines plus a `{"type":"window_end",...}` marker per window
- hang dump: `hang_dumps/hang_<pid>_<time>.json`, plus `_structured.json` from `hang_formatter.py`

## Permissions (NFR-05)
Linux Yama `ptrace_scope`: 0 = same user can attach, 1 = child processes
only, 2 = admin only, 3 = disabled. `permissions.py` checks this first and
prints a clear error. Only call frames are captured. No request payloads or
environment secrets are stored, and source lines are dropped by default.

## Tests
```
python -m unittest discover -s sampler/tests -t . -v
```
Tests use sample data and mocks. Some Linux-only tests are skipped on other
systems.

## Status
- Code for all modules is done and unit-tested.
- Live run against Python 3.15 and the simulator: <update this line honestly>
- Known limitation: the streamer re-attaches for every 2 second window, so
  short gaps between windows are possible.
- Tachyon flag names and the async dump layout are kept in constants and
  tolerant parsers, so they are easy to adjust after checking real output.
