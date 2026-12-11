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
│   └── schema.json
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

## Current status

This repository is being initialized for Phase 1. Component-specific setup instructions will be added as each track is implemented.
