"""Zero-edit production launcher attaching TachyonPulse blocker detection to ASGI apps."""

from __future__ import annotations

import argparse
import importlib
import json
import os
from pathlib import Path
import sys
from typing import Any, Callable

from aggregator.security_guard import release_tachyon_monitoring_tools, strip_local_variables
from sampler.blocker_hook import CoroBlockerHook


def load_target_app(app_spec: str) -> Any:
    """Import an ASGI target formatted as `'module.path:attribute'` without editing it."""
    if ":" not in app_spec:
        raise ValueError(f"Expected 'module:attr' format, got {app_spec!r}")
    module_name, attr_name = app_spec.split(":", 1)
    module_name = module_name.strip()
    attr_name = attr_name.strip()
    if not module_name or not attr_name:
        raise ValueError(f"Invalid app target {app_spec!r}")

    cwd = str(Path.cwd())
    if cwd not in sys.path:
        sys.path.insert(0, cwd)

    module = importlib.import_module(module_name)
    if not hasattr(module, attr_name):
        raise AttributeError(f"Module {module_name!r} has no attribute {attr_name!r}")
    return getattr(module, attr_name)


def save_sanitized_alerts(alerts: list[dict[str, Any]], output_path: str | Path) -> Path:
    """Write NFR-05 sanitized blocker alerts to disk as formatted JSON."""
    target = Path(output_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    cleaned = strip_local_variables(alerts)
    target.write_text(json.dumps(cleaned, indent=2), encoding="utf-8")
    return target


def launch_asgi_app(
    app_spec: str = "simulator.main:app",
    host: str = "127.0.0.1",
    port: int = 8000,
    threshold_ms: float = 20.0,
    critical_ms: float = 50.0,
    cooldown_ms: float = 0.0,
    enable_hook: bool = True,
    alerts_out: str | Path | None = None,
    log_level: str = "warning",
    runner: Callable[..., Any] | None = None,
) -> list[dict[str, Any]]:
    """Run any ASGI app under uvicorn with optional zero-edit CoroBlockerHook attached."""
    target_app = load_target_app(app_spec)
    if runner is None:
        try:
            import uvicorn  # type: ignore[import-not-found]
        except ImportError as exc:
            raise RuntimeError(
                "uvicorn is required to launch live ASGI servers (pip install uvicorn)"
            ) from exc
        runner = uvicorn.run

    hook: CoroBlockerHook | None = None
    if enable_hook:
        hook = CoroBlockerHook(
            pid=os.getpid(),
            threshold_ms=threshold_ms,
            critical_ms=critical_ms,
            cooldown_ms=cooldown_ms,
            record_slices=False,
        )
        hook.start()

    alerts: list[dict[str, Any]] = []
    flushed_count = 0

    # Flush alerts live on new breaches so hard termination cannot lose captured blockers.
    async def _wrapped_app(scope: dict[str, Any], receive: Any, send: Any) -> None:
        nonlocal flushed_count
        try:
            await target_app(scope, receive, send)
        finally:
            if alerts_out is not None and hook is not None and len(hook.alerts) > flushed_count:
                snapshot = list(hook.alerts)
                save_sanitized_alerts(snapshot, alerts_out)
                flushed_count = len(snapshot)

    app_to_run = _wrapped_app if (hook is not None and alerts_out is not None) else target_app

    try:
        runner(app_to_run, host=host, port=port, log_level=log_level)
    finally:
        if hook is not None:
            try:
                alerts = strip_local_variables(hook.stop())
            finally:
                release_tachyon_monitoring_tools()
        if alerts_out is not None:
            save_sanitized_alerts(alerts, alerts_out)
    return alerts


def build_arg_parser() -> argparse.ArgumentParser:
    """Build CLI argument parser for zero-edit ASGI blocker profiling."""
    parser = argparse.ArgumentParser(
        description="Launch an ASGI/FastAPI app with zero-edit TachyonPulse blocker detection."
    )
    parser.add_argument(
        "target",
        nargs="?",
        default=None,
        help="Optional positional ASGI import spec (e.g. simulator.main:app)",
    )
    parser.add_argument(
        "--app",
        default="simulator.main:app",
        help="Target ASGI import spec in 'module:attr' format (default: simulator.main:app)",
    )
    parser.add_argument("--host", default="127.0.0.1", help="Bind host (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=8000, help="Bind port (default: 8000)")
    parser.add_argument(
        "--threshold-ms",
        type=float,
        default=20.0,
        help="Warning blocker threshold in ms (default: 20.0)",
    )
    parser.add_argument(
        "--critical-ms",
        type=float,
        default=50.0,
        help="Critical blocker threshold in ms (default: 50.0)",
    )
    parser.add_argument(
        "--cooldown-ms",
        type=float,
        default=0.0,
        help="Optional per-coroutine cooldown in ms (default: 0.0)",
    )
    parser.add_argument(
        "--no-hook",
        action="store_true",
        help="Disable CoroBlockerHook for clean baseline RPS benchmarking",
    )
    parser.add_argument(
        "--alerts-out",
        default=None,
        help="Optional path to save captured sanitized blocker alerts JSON",
    )
    parser.add_argument(
        "--log-level",
        default="warning",
        help="Uvicorn log level (default: warning)",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint for launching unmodified ASGI apps with or without blocker hooks."""
    args = build_arg_parser().parse_args(argv)
    alerts = launch_asgi_app(
        app_spec=args.target or args.app,
        host=args.host,
        port=args.port,
        threshold_ms=args.threshold_ms,
        critical_ms=args.critical_ms,
        cooldown_ms=args.cooldown_ms,
        enable_hook=not args.no_hook,
        alerts_out=args.alerts_out,
        log_level=args.log_level,
    )
    print(f"TachyonPulse launcher exited cleanly (alerts={len(alerts)}, hook={not args.no_hook}).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
