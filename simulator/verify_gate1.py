"""Acceptance Gate 1 verification: detect the exact 50ms blocking coroutine under load."""

from __future__ import annotations

import argparse
import asyncio
import json
from pathlib import Path
import subprocess
import sys
import time
from typing import Any
import urllib.request

from jsonschema import Draft202012Validator, FormatChecker
import websockets

REPO_ROOT = Path(__file__).resolve().parent.parent
SCHEMA_PATH = REPO_ROOT / "docs" / "schema.json"
EXPECTED_COROUTINE_SUBSTR = "blockers.py:trigger_event_loop_blocker"


def _wait_for_health(base_url: str, timeout_seconds: float = 15.0) -> None:
    """Poll GET /health until the simulator responds with HTTP 200."""
    deadline = time.monotonic() + timeout_seconds
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(f"{base_url}/health", timeout=1.5) as resp:
                if resp.status == 200:
                    return
        except Exception:
            time.sleep(0.25)
    raise TimeoutError(f"Simulator did not become healthy at {base_url}/health")


def _http_post_block(base_url: str) -> dict[str, Any]:
    """Send POST /stress/block to trigger the fixed 50ms synchronous blocker."""
    req = urllib.request.Request(f"{base_url}/stress/block", data=b"", method="POST")
    with urllib.request.urlopen(req, timeout=5.0) as resp:
        if resp.status != 200:
            raise RuntimeError(f"POST /stress/block returned HTTP {resp.status}")
        return json.loads(resp.read().decode("utf-8"))


def _http_get_health(base_url: str) -> int:
    """Send GET /health as background traffic alongside /stress/block."""
    with urllib.request.urlopen(f"{base_url}/health", timeout=5.0) as resp:
        return int(resp.status)


async def _collect_gate1_evidence(
    host: str,
    port: int,
    block_requests: int,
    listen_seconds: float,
) -> dict[str, Any]:
    """Connect to live /ws/stream, trigger POST /stress/block load, and validate alerts."""
    base_url = f"http://{host}:{port}"
    ws_url = f"ws://{host}:{port}/ws/stream"

    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    validator = Draft202012Validator(schema, format_checker=FormatChecker())

    received: list[dict[str, Any]] = []
    block_responses: list[dict[str, Any]] = []
    health_statuses: list[int] = []

    async with websockets.connect(ws_url) as ws:
        # Read initial connected status message so ProfilerSession & CoroBlockerHook are active.
        initial_msg = json.loads(await asyncio.wait_for(ws.recv(), timeout=5.0))
        validator.validate(initial_msg)
        received.append(initial_msg)

        async def _drive_load() -> None:
            for _ in range(block_requests):
                health_statuses.append(await asyncio.to_thread(_http_get_health, base_url))
                block_responses.append(await asyncio.to_thread(_http_post_block, base_url))
                await asyncio.sleep(0.15)

        load_task = asyncio.create_task(_drive_load())

        deadline = time.monotonic() + listen_seconds
        while time.monotonic() < deadline:
            remaining = max(0.1, deadline - time.monotonic())
            try:
                raw = await asyncio.wait_for(ws.recv(), timeout=min(remaining, 3.0))
            except asyncio.TimeoutError:
                if load_task.done() and any(
                    m.get("event") == "blocker_alert" for m in received
                ):
                    break
                continue
            msg = json.loads(raw)
            validator.validate(msg)
            received.append(msg)
            if load_task.done() and any(
                m.get("event") == "blocker_alert"
                and EXPECTED_COROUTINE_SUBSTR in m.get("data", {}).get("coroutine", "")
                for m in received
            ):
                break

        await load_task

    blocker_alerts = [m for m in received if m.get("event") == "blocker_alert"]
    stack_updates = [m for m in received if m.get("event") == "stack_update"]
    matching_alerts = [
        m
        for m in blocker_alerts
        if EXPECTED_COROUTINE_SUBSTR in m.get("data", {}).get("coroutine", "")
        and float(m.get("data", {}).get("duration_ms", 0.0)) >= 45.0
    ]

    passed = (
        len(block_responses) == block_requests
        and all(code == 200 for code in health_statuses)
        and len(matching_alerts) >= 1
    )

    return {
        "status": "PASS" if passed else "FAIL",
        "ws_url": ws_url,
        "block_requests_sent": len(block_responses),
        "health_requests_ok": sum(1 for code in health_statuses if code == 200),
        "total_ws_messages_validated": len(received),
        "stack_update_count": len(stack_updates),
        "blocker_alert_count": len(blocker_alerts),
        "matching_50ms_blocker_alerts": len(matching_alerts),
        "sample_blocker_alert": matching_alerts[0] if matching_alerts else None,
        "sample_stack_update": stack_updates[0] if stack_updates else None,
        "sample_block_http_response": block_responses[0] if block_responses else None,
    }


def run_gate1(
    host: str = "127.0.0.1",
    port: int = 18004,
    block_requests: int = 5,
    listen_seconds: float = 8.0,
) -> dict[str, Any]:
    """Start unmodified uvicorn simulator, run Gate 1 checks, and shut down cleanly."""
    server_proc = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "simulator.main:app",
            "--host",
            host,
            "--port",
            str(port),
        ],
        cwd=REPO_ROOT,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        _wait_for_health(f"http://{host}:{port}", timeout_seconds=15.0)
        return asyncio.run(
            _collect_gate1_evidence(
                host=host,
                port=port,
                block_requests=block_requests,
                listen_seconds=listen_seconds,
            )
        )
    finally:
        if server_proc.poll() is None:
            server_proc.terminate()
            try:
                server_proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                server_proc.kill()
                server_proc.wait(timeout=3)


def main() -> None:
    """CLI entry point for Acceptance Gate 1 verification."""
    parser = argparse.ArgumentParser(description="Verify Acceptance Gate 1 (50ms blocker detection).")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=18004)
    parser.add_argument("--block-requests", type=int, default=5)
    parser.add_argument("--listen-seconds", type=float, default=8.0)
    args = parser.parse_args()

    report = run_gate1(
        host=args.host,
        port=args.port,
        block_requests=args.block_requests,
        listen_seconds=args.listen_seconds,
    )
    print(json.dumps(report, indent=2))
    if report["status"] != "PASS":
        raise SystemExit(1)


if __name__ == "__main__":
    main()
