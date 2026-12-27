"""Health-check monitor: triggers a one-shot hang dump on timeouts (FR-08)."""
import argparse
import json
import os
import sys
import time
import urllib.request


from sampler.dumper import dump_stacks
from sampler.safe_attach import process_alive
from sampler.hang_dumper import capture_hang_dump


def check_health(url, timeout=3.0):
    """True if the URL answers with a 2xx status in time. Never raises."""
    try:
        with urllib.request.urlopen(url, timeout=timeout) as resp:
            return 200 <= resp.status < 300
    except Exception:  # timeout, refused, 5xx, DNS error...
        return False


class HealthMonitor:
    def __init__(self, pid, url, interval=5.0, timeout=3.0,
                 failures_to_trigger=2, cooldown=60.0, out_dir="hang_dumps",
                 check_fn=check_health, dump_fn=dump_stacks,
                 alive_fn=process_alive, sleep_fn=time.sleep, clock_fn=time.time):
        if pid <= 0:
            raise ValueError("pid must be greater than 0")
        if not url.startswith(("http://", "https://")):
            raise ValueError("url must start with http:// or https://")
        if min(interval, timeout, failures_to_trigger) <= 0 or cooldown < 0:
            raise ValueError("interval, timeout and failures_to_trigger must be > 0")
        self.pid, self.url = pid, url
        self.interval, self.timeout = interval, timeout
        self.failures_to_trigger, self.cooldown = failures_to_trigger, cooldown
        self.out_dir = out_dir
        self.check_fn, self.dump_fn, self.alive_fn = check_fn, dump_fn, alive_fn
        self.sleep_fn, self.clock_fn = sleep_fn, clock_fn
        self.failures = 0
        self.last_dump_at = None
        self.dump_paths = []

    def _write_dump(self, text, now):
        os.makedirs(self.out_dir, exist_ok=True)
        path = os.path.join(self.out_dir, f"hang_{self.pid}_{int(now)}.json")
        record = {
            "type": "hang_dump",
            "pid": self.pid,
            "url": self.url,
            "timestamp": now,
            "failures": self.failures,
            "dump": text,
        }
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(record, fh, indent=2)
        return path

    def check_once(self):
        """Run one health check. Returns an event dict. Never raises."""
        if not self.alive_fn(self.pid):
            return {"event": "target_exited"}

        if self.check_fn(self.url, self.timeout):
            self.failures = 0
            return {"event": "healthy"}

        self.failures += 1
        if self.failures < self.failures_to_trigger:
            return {"event": "unhealthy", "failures": self.failures}

        now = self.clock_fn()
        if self.last_dump_at is not None and now - self.last_dump_at < self.cooldown:
            return {"event": "cooldown", "failures": self.failures}

        try:
            path, _ = capture_hang_dump(
                self.pid, self.url, self.failures, self.out_dir,
                dump_fn=self.dump_fn, clock_fn=lambda: now,
            )
        except Exception as exc:  # dump or disk error must not kill the monitor  # dump or disk error must not kill the monitor
            return {"event": "dump_failed", "error": str(exc)}

        self.last_dump_at = now
        self.dump_paths.append(path)
        return {"event": "hang_dump", "path": path, "failures": self.failures}

    def run(self, max_checks=None, on_event=None):
        """Loop until the target exits, Ctrl+C, or max_checks. Returns a summary."""
        checks = 0
        try:
            while max_checks is None or checks < max_checks:
                event = self.check_once()
                checks += 1
                if on_event:
                    on_event(event)
                if event["event"] == "target_exited":
                    break
                self.sleep_fn(self.interval)
        except KeyboardInterrupt:
            pass
        return {"checks": checks, "dumps": list(self.dump_paths)}


def main(argv=None):
    p = argparse.ArgumentParser(
        prog="tachyonpulse-health",
        description="Watch a health endpoint and take a hang dump when it times out.",
    )
    p.add_argument("--pid", type=int, required=True)
    p.add_argument("--url", default="http://localhost:8000/health")
    p.add_argument("--interval", type=float, default=5.0)
    p.add_argument("--timeout", type=float, default=3.0)
    p.add_argument("--failures", type=int, default=2,
                   help="Consecutive failures before a dump (default: 2)")
    p.add_argument("--cooldown", type=float, default=60.0)
    p.add_argument("--out-dir", default="hang_dumps")
    p.add_argument("--max-checks", type=int, default=None)
    args = p.parse_args(argv)
    try:
        monitor = HealthMonitor(args.pid, args.url, args.interval, args.timeout,
                                args.failures, args.cooldown, args.out_dir)
    except ValueError as exc:
        p.error(str(exc))
    summary = monitor.run(args.max_checks, on_event=lambda e: print(e, file=sys.stderr))
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()