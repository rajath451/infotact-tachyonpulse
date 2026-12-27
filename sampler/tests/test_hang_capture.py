"""Hang capture tests (no Python 3.15 or live process needed)."""
import json
import os
import tempfile
import unittest

from sampler.dumper import DumpError
from sampler.hang_dumper import HangDumpError, capture_hang_dump


def ok_dump(pid, **kw):
    return f"Stack dump for PID {pid} async={kw.get('async_aware')}"


class TestHangCapture(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def test_writes_json_record(self):
        path, record = capture_hang_dump(
            42, "http://x/health", 2, self.tmp.name,
            dump_fn=ok_dump, clock_fn=lambda: 1000.0)
        with open(path, encoding="utf-8") as fh:
            saved = json.load(fh)
        self.assertEqual(saved["type"], "hang_dump")
        self.assertEqual(saved["pid"], 42)
        self.assertEqual(saved["failures"], 2)
        self.assertTrue(saved["async_aware"])
        self.assertEqual(saved["warnings"], [])
        self.assertIn("async=True", saved["dump"])

    def test_falls_back_to_threads_only(self):
        def flaky(pid, **kw):
            if kw.get("async_aware"):
                raise DumpError("async walk failed")
            return "threads only dump"
        path, record = capture_hang_dump(
            42, out_dir=self.tmp.name, dump_fn=flaky, clock_fn=lambda: 1.0)
        self.assertFalse(record["async_aware"])
        self.assertEqual(record["dump"], "threads only dump")
        self.assertIn("async walk failed", record["warnings"][0])

    def test_both_attempts_fail(self):
        def broken(pid, **kw):
            raise DumpError("permission denied")
        with self.assertRaises(HangDumpError) as ctx:
            capture_hang_dump(42, out_dir=self.tmp.name, dump_fn=broken)
        self.assertIn("permission denied", str(ctx.exception))

    def test_same_second_does_not_overwrite(self):
        p1, _ = capture_hang_dump(42, out_dir=self.tmp.name,
                                  dump_fn=ok_dump, clock_fn=lambda: 5.0)
        p2, _ = capture_hang_dump(42, out_dir=self.tmp.name,
                                  dump_fn=ok_dump, clock_fn=lambda: 5.0)
        self.assertNotEqual(p1, p2)
        self.assertEqual(len(os.listdir(self.tmp.name)), 2)

    def test_no_temp_file_left_behind(self):
        capture_hang_dump(42, out_dir=self.tmp.name, dump_fn=ok_dump)
        names = os.listdir(self.tmp.name)
        self.assertTrue(all(n.endswith(".json") for n in names))

    def test_unwritable_directory(self):
        blocker = os.path.join(self.tmp.name, "afile")
        with open(blocker, "w") as fh:
            fh.write("x")
        with self.assertRaises(HangDumpError):
            capture_hang_dump(42, out_dir=os.path.join(blocker, "sub"),
                              dump_fn=ok_dump)


if __name__ == "__main__":
    unittest.main()