"""Unit tests for the TachyonPulse sampler (no Python 3.15 or live PID needed)."""
import sys
import unittest

from sampler import formatter as fmt
from sampler.attacher import build_command
from sampler.cli import parse_args
from sampler.modes import SamplingMode, mode_flags, parse_mode
from sampler.permissions import PermissionCheckError, check_permissions


class TestFormatter(unittest.TestCase):
    def test_parse_valid_line(self):
        self.assertEqual(fmt.parse_folded_line("a;b;c 12"), ("a;b;c", 12))

    def test_parse_bad_lines_return_none(self):
        for bad in ["", "   ", "nocount", "a;b x", "a;b 0", "a;b -3"]:
            self.assertIsNone(fmt.parse_folded_line(bad), bad)

    def test_merge_duplicates(self):
        totals = fmt.merge_stacks(["a;b 2", "a;b 3", "c 1", "junk"])
        self.assertEqual(totals["a;b"], 5)
        self.assertEqual(totals["c"], 1)

    def test_records_sorted_busiest_first(self):
        records = fmt.to_records(["x 1", "y 9", "z 4"])
        self.assertEqual([r[fmt.KEY_STACK] for r in records], ["y", "z", "x"])
        self.assertEqual(records[0][fmt.KEY_FRAMES], ["y"])

    def test_payload_has_expected_keys(self):
        payload = fmt.build_payload(123, SamplingMode.CPU, 1000, ["a;b 2"])
        for key in (fmt.KEY_PID, fmt.KEY_MODE, fmt.KEY_FREQ,
                    fmt.KEY_TIMESTAMP, fmt.KEY_SAMPLES):
            self.assertIn(key, payload)
        self.assertEqual(payload[fmt.KEY_MODE], "cpu")

    def test_folded_text_roundtrip(self):
        records = fmt.to_records(["a;b 2", "c 1"])
        self.assertEqual(fmt.to_folded_text(records), "a;b 2\nc 1")


class TestModes(unittest.TestCase):
    def test_parse_mode_valid(self):
        self.assertEqual(parse_mode("GIL"), SamplingMode.GIL)

    def test_parse_mode_invalid(self):
        with self.assertRaises(ValueError):
            parse_mode("turbo")

    def test_mode_flags_all_threads(self):
        self.assertIn("-a", mode_flags(SamplingMode.WALL, all_threads=True))
        self.assertNotIn("-a", mode_flags(SamplingMode.WALL, all_threads=False))


class TestAttacherCommand(unittest.TestCase):
    def test_build_command(self):
        cmd = build_command(4321, 1000, 5, "/tmp/out.txt", python_exe="python3.15")
        self.assertEqual(cmd[0], "python3.15")
        self.assertIn("attach", cmd)
        self.assertIn("1000hz", cmd)
        self.assertEqual(cmd[-1], "4321")  # PID is last


class TestCli(unittest.TestCase):
    def test_defaults(self):
        args = parse_args(["--pid", "100"])
        self.assertEqual(args.freq, 1000)
        self.assertEqual(args.mode, "wall")
        self.assertFalse(args.all_threads)

    def test_invalid_values_exit(self):
        for bad in (["--pid", "0"], ["--pid", "5", "--freq", "0"],
                    ["--pid", "5", "--duration", "-1"], []):
            with self.assertRaises(SystemExit):
                parse_args(bad)


class TestPermissions(unittest.TestCase):
    @unittest.skipUnless(sys.platform.startswith("linux"), "Linux-only check")
    def test_missing_process_raises(self):
        with self.assertRaises(PermissionCheckError):
            check_permissions(99999999)


if __name__ == "__main__":
    unittest.main()