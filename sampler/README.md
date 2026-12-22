# TachyonPulse Sampler (Track A, Member 1)

External sampler for live Python 3.15 processes. It attaches by PID using
Tachyon (`profiling.sampling`) with no target code changes and no restart.

## Modules
- `cli.py`: command-line entry point (--pid, --freq, --duration, --mode, -a, --async-aware)
- `permissions.py`: ptrace_scope and memory-read checks before attaching
- `attacher.py`: runs Tachyon attach and returns folded stacks
- `modes.py`: wall / cpu / gil / exception modes and async flags
- `formatter.py`: folded stacks to tagged records (thread vs task)
- `dumper.py`: one-shot stack snapshot (used later for hang dumps)
- `safe_attach.py`: fault-tolerant wrapper with retries
- `demo_check.py`: Gate 1 check that a blocking call is pinpointed

## Usage (Linux, Python 3.15)
```
python3.15 -m sampler.cli --pid 1234 --duration 10 --mode wall -a --async-aware
python3.15 -m sampler.dumper --pid 1234 --async-aware
python3.15 -m sampler.demo_check --pid 1234 --marker sleep
```

## Tests
```
python -m unittest discover -s sampler/tests -t . -v
```

## Status
- Week 1 (CLI, permissions, attach, modes, formatter): code done
- Week 2 (async-aware, tagging, fault tolerance, demo check): code done
- Live run against Python 3.15 and the simulator: see ENV_NOTES.md
