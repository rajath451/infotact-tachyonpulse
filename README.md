# TachyonPulse

TachyonPulse is a Python application profiling and observability project focused on collecting stack samples, aggregating folded stack traces, detecting event-loop blockers, and visualizing profiling telemetry through a live dashboard.

## Week 1 implementation scope (December 5–11, 2026)

- **Track A – Python sampler:** attach to a target process, collect stack samples, and format folded-frame records.
- **Track A – Rust core and blocker detector:** aggregate folded stacks and detect blocking synchronous work in async coroutines.
- **Track B – Simulator and streaming (Team Lead):** provide a FastAPI workload simulator and mock WebSocket telemetry.
- **Track B – Dashboard:** render flame graphs and blocker alerts in a React dashboard.

## Repository layout

```text
TachyonPulse/
├── README.md
├── LICENSE
├── docs/
│   ├── schema.json
│   ├── day6-load-test.md
│   ├── test-status.md
│   └── week2_capture.json
├── simulator/
│   └── routes/
├── sampler/
├── aggregator/
├── dashboard/
│   └── src/
│       ├── components/
│       ├── mocks/
│       └── hooks/
└── tests/
```

## Shared telemetry contract

`docs/schema.json` is the shared contract for stack samples, folded stack aggregates, blocker alerts, and WebSocket messages.

Important conventions:

- Timestamps are UTC ISO 8601 strings.
- Durations are expressed in milliseconds unless a field explicitly says otherwise.
- Stack frames are ordered from the outermost/root frame to the innermost/leaf frame.
- `sample_count` is a positive integer.
- `percentage` is a value from 0 through 100.
- WebSocket messages use an `event` discriminator and a `data` payload.
- Producers should validate payloads against the schema before publishing them.

The schema is intentionally a transport contract. It does not prescribe the internal implementation of the Python sampler, Rust aggregator, simulator, or frontend.

## Development setup

The Week 1 components are developed independently. Each team member should work on their assigned branch and commit meaningful progress daily.

### Suggested workflow

```bash
git status
git checkout <your-branch>
git pull origin <your-branch>
# make your changes
git add .
git commit -m "type: describe the change"
git push origin <your-branch>
```

Use pull requests to merge completed work into `main`. The team lead reviews integration changes and checks that telemetry payloads conform to `docs/schema.json`.

## Team workflow

1. Agree on the shared schema before implementing producers and consumers.
2. Keep changes within the assigned track where possible.
3. Do not silently change shared field names or units. Discuss contract changes with the team.
4. Add or update tests when changing payload behavior.
5. Never commit API keys, passwords, access tokens, or local environment files.

## Building Rust, Running Tests & Zero-Edit Launcher (Week 2)

> Runtime notes: Event-loop blocker hooks use `sys.monitoring` (introduced in Python 3.12 via PEP 669) running on Python 3.15 alongside `profiling.sampling`. Design target for profiler runtime overhead (`NFR-01`) is `< 2%` (synthetic median verified in `tests/test_end_to_end_integration.py`).  
> (I/O-heavy synthetic check: most of each request is `asyncio.sleep`, so it verifies loop-level overhead only. The throughput evidence comes from the Locust runs in `docs/day7-overhead-results.md`.)

### 1. Install Python & Test Dependencies

```powershell
pip install -r requirements.txt
```

### 2. Build & Test the Rust + PyO3 Aggregator (`aggregator/`)

Requires Rust (`cargo` / `rustc`) and `maturin` installed in the active virtual environment:

```powershell
cd aggregator
cargo test --tests
maturin develop --release
cd ..
```

*(If `tachyonpulse_aggregator` is not compiled on a host machine, Python unit tests for PyO3 automatically skip cleanly while the rest of the suite runs.)*

### 3. Run the Python Test Suite

```powershell
python -m pytest tests -v
```

### 4. Zero-Edit ASGI / FastAPI Blocker Launcher

Attach `CoroBlockerHook` (`> 20ms` warning, `>= 50ms` critical) to any ASGI app such as `simulator.main:app` **without editing target application code**:

```powershell
# Profiled run (captures sanitized blocker alerts JSON):
python -m aggregator.launcher simulator.main:app --port 8000 --alerts-out blocker_alerts.json

# Baseline run for RPS comparison (hook disabled):
python -m aggregator.launcher simulator.main:app --port 8000 --no-hook
```

### 5. Week 2 Static Snapshot Export (`docs/week2_capture.json`)

`docs/week2_capture.json` contains a captured Track A export (async coroutine stacks, thread stacks, `> 20ms`/`>= 50ms` blocker alerts, and WebSocket message envelopes) validated strictly against `docs/schema.json` for dashboard verification.

## Current status

Week 1 core profiling, Rust/PyO3 aggregation, and Week 2 modular blocker pipeline, `security_guard` (`NFR-05`), zero-edit `aggregator.launcher`, and `docs/week2_capture.json` schema export are implemented on the `sanskruti` branch. See `docs/test-status.md` for verified local test results.
