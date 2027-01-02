"""Health monitor tests (no Python 3.15 or live process needed)."""
import json
import os
import tempfile
import unittest

from sampler.dumper import DumpError
from sampler.health_monitor import HealthMonitor


def make(tmp, healthy=False, alive=True, dump=None, **kw):
    return HealthMonitor(
        42, "http://localhost:8000/health", out_dir=tmp,
        check_fn=lambda url, timeout: healthy,
        alive_fn=lambda pid: alive,
        dump_fn=dump or (lambda pid, **k: "Stack dump for PID 42"),
        sleep_fn=lambda s: None, clock_fn=kw.pop("clock_fn", lambda: 1000.0), **kw,
    )


class TestHealthMonitor(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def test_healthy_resets_failures(self):
        m = make(self.tmp.name, healthy=True)
        m.failures = 1
        self.assertEqual(m.check_once()["event"], "healthy")
        self.assertEqual(m.failures, 0)

    def test_no_dump_before_threshold(self):
        m = make(self.tmp.name, failures_to_trigger=3)
        self.assertEqual(m.check_once()["event"], "unhealthy")
        self.assertEqual(m.check_once()["event"], "unhealthy")
        self.assertEqual(m.dump_paths, [])

    def test_dump_after_threshold_writes_json(self):
        m = make(self.tmp.name, failures_to_trigger=2)
        m.check_once()
        event = m.check_once()
        self.assertEqual(event["event"], "hang_dump")
        with open(event["path"], encoding="utf-8") as fh:
            record = json.load(fh)
        self.assertEqual(record["pid"], 42)
        self.assertEqual(record["type"], "hang_dump")
        self.assertIn("Stack dump", record["dump"])

    def test_cooldown_prevents_repeat_dumps(self):
        m = make(self.tmp.name, failures_to_trigger=1, cooldown=60)
        self.assertEqual(m.check_once()["event"], "hang_dump")
        self.assertEqual(m.check_once()["event"], "cooldown")
        self.assertEqual(len(m.dump_paths), 1)

    def test_target_exited(self):
        m = make(self.tmp.name, alive=False)
        self.assertEqual(m.check_once()["event"], "target_exited")

    def test_dump_failure_does_not_crash(self):
        def boom(pid, **k):
            raise DumpError("permission denied")
        m = make(self.tmp.name, failures_to_trigger=1, dump=boom)
        event = m.check_once()
        self.assertEqual(event["event"], "dump_failed")
        self.assertIn("permission", event["error"])

    def test_run_stops_at_max_checks(self):
        m = make(self.tmp.name, healthy=True)
        summary = m.run(max_checks=3)
        self.assertEqual(summary["checks"], 3)

    def test_run_stops_when_target_exits(self):
        m = make(self.tmp.name, alive=False)
        self.assertEqual(m.run(max_checks=10)["checks"], 1)

    def test_invalid_arguments(self):
        for kwargs in ({"pid": 0}, {"url": "file:///etc/passwd"},
                       {"interval": 0}, {"failures_to_trigger": 0}):
            args = {"pid": 42, "url": "http://x/health"}
            args.update(kwargs)
            with self.assertRaises(ValueError, msg=str(kwargs)):
                HealthMonitor(**args)


if __name__ == "__main__":
    unittest.main()