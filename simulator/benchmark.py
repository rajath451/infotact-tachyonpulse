"""Reproducible Locust benchmark runner for the TachyonPulse FastAPI simulator."""

from __future__ import annotations

import argparse
import csv
from dataclasses import asdict, dataclass
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
import tempfile
import time
import urllib.request

import psutil

from sampler.attacher import attach_and_sample

REPO_ROOT = Path(__file__).resolve().parent.parent
LOCUSTFILE_PATH = REPO_ROOT / "simulator" / "locustfile.py"


@dataclass(frozen=True)
class EndpointMetrics:
    """Per-endpoint Locust metrics parsed from CSV output."""

    method: str
    name: str
    requests: int
    failures: int
    rps: float
    avg_ms: float
    median_ms: float
    p95_ms: float
    p99_ms: float
    max_ms: float


def _wait_for_health(base_url: str, timeout_seconds: float = 15.0) -> None:
    """Poll GET /health until the simulator responds with HTTP 200."""
    deadline = time.monotonic() + timeout_seconds
    health_url = f"{base_url}/health"
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(health_url, timeout=1.5) as resp:
                if resp.status == 200:
                    return
        except Exception:
            time.sleep(0.25)
    raise TimeoutError(f"Simulator did not become healthy at {health_url} within {timeout_seconds}s")


def _run_locust_phase(
    base_url: str,
    users: int,
    spawn_rate: int,
    duration_seconds: int,
    csv_prefix: Path | None = None,
) -> subprocess.CompletedProcess[str]:
    """Execute a headless Locust run against simulator/locustfile.py."""
    cmd = [
        sys.executable,
        "-m",
        "locust",
        "-f",
        str(LOCUSTFILE_PATH),
        "--headless",
        "-u",
        str(users),
        "-r",
        str(spawn_rate),
        "-t",
        f"{duration_seconds}s",
        "--host",
        base_url,
        "--only-summary",
    ]
    if csv_prefix is not None:
        cmd.extend(["--csv", str(csv_prefix)])
    return subprocess.run(cmd, cwd=REPO_ROOT, capture_output=True, text=True, check=False)


def _sample_process_resources(
    proc: psutil.Process,
    stop_at_monotonic: float,
    interval_seconds: float = 0.5,
) -> tuple[list[float], list[float]]:
    """Sample CPU% and RSS MB of the target server process until ``stop_at_monotonic``."""
    cpu_samples: list[float] = []
    rss_samples_mb: list[float] = []
    # Prime cpu_percent so subsequent readings reflect real intervals.
    try:
        proc.cpu_percent(interval=None)
    except psutil.Error:
        return cpu_samples, rss_samples_mb

    while time.monotonic() < stop_at_monotonic:
        time.sleep(interval_seconds)
        try:
            if not proc.is_running():
                break
            cpu_samples.append(proc.cpu_percent(interval=None))
            rss_samples_mb.append(proc.memory_info().rss / (1024 * 1024))
        except psutil.Error:
            break
    return cpu_samples, rss_samples_mb


def _parse_locust_stats_csv(stats_csv_path: Path) -> tuple[EndpointMetrics, list[EndpointMetrics]]:
    """Parse aggregated and per-endpoint metrics from Locust's *_stats.csv."""
    endpoints: list[EndpointMetrics] = []
    aggregated: EndpointMetrics | None = None

    with stats_csv_path.open("r", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        for row in reader:
            item = EndpointMetrics(
                method=(row.get("Type") or "").strip(),
                name=(row.get("Name") or "").strip(),
                requests=int(row["Request Count"]),
                failures=int(row["Failure Count"]),
                rps=round(float(row["Requests/s"]), 2),
                avg_ms=round(float(row["Average Response Time"]), 2),
                median_ms=round(float(row["Median Response Time"]), 2),
                p95_ms=round(float(row["95%"]), 2),
                p99_ms=round(float(row["99%"]), 2),
                max_ms=round(float(row["Max Response Time"]), 2),
            )
            if item.name == "Aggregated":
                aggregated = item
            else:
                endpoints.append(item)

    if aggregated is None:
        raise RuntimeError(f"Aggregated row missing in {stats_csv_path}")
    return aggregated, endpoints


def _resolve_worker_pid(launcher_pid: int) -> int:
    """Resolve the actual Python worker PID (handles Windows venv launcher stubs)."""
    parent = psutil.Process(launcher_pid)
    children = parent.children(recursive=True)
    return children[-1].pid if children else launcher_pid


def run_benchmark(
    host: str = "127.0.0.1",
    port: int = 18002,
    users: int = 2,
    spawn_rate: int = 1,
    warmup_seconds: int = 5,
    duration_seconds: int = 60,
    attach_sampler: bool = False,
    sampler_freq: int = 1000,
    python_exe: str | None = None,
    json_out: Path | None = None,
) -> dict[str, object]:
    """Start uvicorn simulator.main:app, warm up, and run the Locust benchmark."""
    base_url = f"http://{host}:{port}"
    target_python = python_exe or sys.executable
    server_cmd = [
        target_python,
        "-m",
        "uvicorn",
        "simulator.main:app",
        "--host",
        host,
        "--port",
        str(port),
    ]
    server_proc = subprocess.Popen(
        server_cmd,
        cwd=REPO_ROOT,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        text=True,
    )

    try:
        _wait_for_health(base_url, timeout_seconds=15.0)
        worker_pid = _resolve_worker_pid(server_proc.pid)
        ps_proc = psutil.Process(worker_pid)

        if warmup_seconds > 0:
            warmup_res = _run_locust_phase(
                base_url=base_url,
                users=users,
                spawn_rate=spawn_rate,
                duration_seconds=warmup_seconds,
            )
            if warmup_res.returncode != 0:
                raise RuntimeError(f"Warm-up failed: {warmup_res.stderr}")

        sampler_lines: list[str] = []
        sampler_error: str | None = None
        sampler_thread = None

        with tempfile.TemporaryDirectory() as tmp_dir:
            csv_prefix = Path(tmp_dir) / "bench"
            if attach_sampler:
                import threading

                def _run_sampler() -> None:
                    nonlocal sampler_lines, sampler_error
                    try:
                        sampler_lines = attach_and_sample(
                            pid=worker_pid,
                            freq=sampler_freq,
                            duration=duration_seconds,
                            python_exe=target_python,
                        )
                    except Exception as exc:
                        sampler_error = str(exc)

                sampler_thread = threading.Thread(target=_run_sampler, daemon=True)
                sampler_thread.start()

            # Run Locust in a subprocess while sampling server CPU & RSS.
            locust_cmd = [
                sys.executable,
                "-m",
                "locust",
                "-f",
                str(LOCUSTFILE_PATH),
                "--headless",
                "-u",
                str(users),
                "-r",
                str(spawn_rate),
                "-t",
                f"{duration_seconds}s",
                "--host",
                base_url,
                "--csv",
                str(csv_prefix),
                "--only-summary",
            ]
            locust_proc = subprocess.Popen(
                locust_cmd,
                cwd=REPO_ROOT,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            )
            ps_proc.cpu_percent(interval=None)
            cpu_samples: list[float] = []
            rss_samples_mb: list[float] = []
            while locust_proc.poll() is None:
                time.sleep(0.5)
                try:
                    cpu_samples.append(ps_proc.cpu_percent(interval=None))
                    rss_samples_mb.append(ps_proc.memory_info().rss / (1024 * 1024))
                except psutil.Error:
                    break

            locust_stdout, locust_stderr = locust_proc.communicate(timeout=15)
            if locust_proc.returncode != 0:
                raise RuntimeError(
                    f"Locust exited with {locust_proc.returncode}:\n{locust_stderr}\n{locust_stdout}"
                )

            if sampler_thread is not None:
                sampler_thread.join(timeout=30)
                if sampler_error is not None:
                    raise RuntimeError(f"Sampler attachment failed: {sampler_error}")

            stats_csv = Path(f"{csv_prefix}_stats.csv")
            aggregated, endpoints = _parse_locust_stats_csv(stats_csv)

        result: dict[str, object] = {
            "config": {
                "host": base_url,
                "users": users,
                "spawn_rate": spawn_rate,
                "warmup_seconds": warmup_seconds,
                "duration_seconds": duration_seconds,
                "locustfile": str(LOCUSTFILE_PATH.relative_to(REPO_ROOT)),
                "profiler": (
                    f"sampler/attacher.py (profiling.sampling @ {sampler_freq}Hz)"
                    if attach_sampler
                    else "none (baseline)"
                ),
            },
            "machine": {
                "platform": platform.platform(),
                "python_version": platform.python_version(),
                "logical_cpus": os.cpu_count(),
                "total_ram_gb": round(psutil.virtual_memory().total / (1024**3), 2),
            },
            "server_resources": {
                "server_pid": worker_pid,
                "avg_cpu_percent": round(sum(cpu_samples) / len(cpu_samples), 2)
                if cpu_samples
                else 0.0,
                "max_cpu_percent": round(max(cpu_samples), 2) if cpu_samples else 0.0,
                "avg_rss_mb": round(sum(rss_samples_mb) / len(rss_samples_mb), 2)
                if rss_samples_mb
                else 0.0,
                "max_rss_mb": round(max(rss_samples_mb), 2) if rss_samples_mb else 0.0,
            },
            "sampler": {
                "attached": attach_sampler,
                "captured_folded_lines": len(sampler_lines),
            },
            "aggregated": asdict(aggregated),
            "endpoints": [asdict(ep) for ep in endpoints],
        }

        if json_out is not None:
            json_out.write_text(json.dumps(result, indent=2), encoding="utf-8")

        return result
    finally:
        try:
            for child in psutil.Process(server_proc.pid).children(recursive=True):
                child.terminate()
        except psutil.Error:
            pass
        if server_proc.poll() is None:
            server_proc.terminate()
            try:
                server_proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                server_proc.kill()
                server_proc.wait(timeout=3)


def main() -> None:
    """CLI entry point for simulator/benchmark.py."""
    parser = argparse.ArgumentParser(description="Run TachyonPulse simulator benchmark.")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=18002)
    parser.add_argument("--users", type=int, default=2)
    parser.add_argument("--spawn-rate", type=int, default=1)
    parser.add_argument("--warmup", type=int, default=5)
    parser.add_argument("--duration", type=int, default=60)
    parser.add_argument("--attach-sampler", action="store_true")
    parser.add_argument("--sampler-freq", type=int, default=1000)
    parser.add_argument("--python-exe", default=None)
    parser.add_argument("--json-out", type=Path, default=None)
    args = parser.parse_args()

    result = run_benchmark(
        host=args.host,
        port=args.port,
        users=args.users,
        spawn_rate=args.spawn_rate,
        warmup_seconds=args.warmup,
        duration_seconds=args.duration,
        attach_sampler=args.attach_sampler,
        sampler_freq=args.sampler_freq,
        python_exe=args.python_exe,
        json_out=args.json_out,
    )
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
