"""CLI and sampling mode tests (no Python 3.15 or live process needed)."""
import contextlib
import io
import json
import unittest
from unittest import mock

from sampler import cli
from sampler.attacher import build_command
from sampler.modes import (ASYNC_MODES, SamplingMode, async_flags,
                           mode_flags, parse_mode)

ALL_MODES = ["wall", "cpu", "gil", "exception"]


def ok_result(lines=None):
    return {"status": "ok",
            "lines": ["a;b 3", "c 1"] if lines is None else lines,
            "error": None, "attempts": 1}


def run_main(argv, result=None):
    """Run cli.main with a fake sampler. Returns (stdout_text, fake_mock)."""
    buf = io.StringIO()
    target = "sampler.cli.safe_attach_and_sample"
    with mock.patch(target, return_value=result or ok_result()) as fake:
        with contextlib.redirect_stdout(buf):
            cli.main(argv)
    return buf.getvalue(), fake


class TestModeParsing(unittest.TestCase):
    def test_all_four_modes_accepted(self):
        for mode in ALL_MODES:
            with self.subTest(mode=mode):
                self.assertEqual(cli.parse_args(["--pid", "5", "--mode", mode]).mode, mode)

    def test_invalid_mode_exits(self):
        for bad in ("turbo", "CPU", ""):
            with self.subTest(mode=bad):
                with contextlib.redirect_stderr(io.StringIO()):
                    with self.assertRaises(SystemExit) as ctx:
                        cli.parse_args(["--pid", "5", "--mode", bad])
                self.assertEqual(ctx.exception.code, 2)

    def test_enum_has_exactly_four_modes(self):
        self.assertEqual(sorted(m.value for m in SamplingMode), sorted(ALL_MODES))

    def test_parse_mode_ignores_case(self):
        self.assertEqual(parse_mode("GIL"), SamplingMode.GIL)
        self.assertEqual(parse_mode("Wall"), SamplingMode.WALL)

    def test_parse_mode_invalid_lists_choices(self):
        with self.assertRaises(ValueError) as ctx:
            parse_mode("turbo")
        self.assertIn("wall", str(ctx.exception))

    def test_async_mode_choices(self):
        for mode in ASYNC_MODES:
            args = cli.parse_args(["--pid", "5", "--async-mode", mode])
            self.assertEqual(args.async_mode, mode)

    def test_short_and_long_all_threads_flags(self):
        self.assertTrue(cli.parse_args(["--pid", "5", "-a"]).all_threads)
        self.assertTrue(cli.parse_args(["--pid", "5", "--all-threads"]).all_threads)
        self.assertFalse(cli.parse_args(["--pid", "5"]).all_threads)

    def test_invalid_format_exits(self):
        with contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit):
                cli.parse_args(["--pid", "5", "--format", "xml"])


class TestModeFlags(unittest.TestCase):
    def test_flags_for_every_mode(self):
        for mode in ALL_MODES:
            with self.subTest(mode=mode):
                self.assertEqual(mode_flags(mode), ["--mode", mode])

    def test_enum_and_string_give_same_flags(self):
        self.assertEqual(mode_flags(SamplingMode.CPU), mode_flags("cpu"))

    def test_all_threads_adds_dash_a(self):
        self.assertEqual(mode_flags("wall", all_threads=True), ["--mode", "wall", "-a"])

    def test_invalid_mode_raises(self):
        with self.assertRaises(ValueError):
            mode_flags("turbo")

    def test_async_flags_disabled_is_empty(self):
        self.assertEqual(async_flags(False), [])
        self.assertEqual(async_flags(False, "all"), [])

    def test_async_flags_enabled(self):
        self.assertEqual(async_flags(True, "all"),
                         ["--async-aware", "--async-mode", "all"])

    def test_async_flags_invalid_mode(self):
        with self.assertRaises(ValueError):
            async_flags(True, "some")


class TestCommandBuilding(unittest.TestCase):
    def build(self, **kwargs):
        return build_command(42, 1000, 5, "/tmp/out", python_exe="python3.15", **kwargs)

    def test_each_mode_reaches_the_command(self):
        for mode in ALL_MODES:
            with self.subTest(mode=mode):
                cmd = self.build(mode=mode)
                self.assertEqual(cmd[cmd.index("--mode") + 1], mode)

    def test_pid_is_always_last(self):
        self.assertEqual(self.build(mode="cpu", all_threads=True, async_aware=True)[-1], "42")

    def test_all_threads_flag(self):
        self.assertIn("-a", self.build(all_threads=True))
        self.assertNotIn("-a", self.build(all_threads=False))

    def test_async_flags_only_when_enabled(self):
        self.assertNotIn("--async-aware", self.build())
        cmd = self.build(async_aware=True, async_mode="all")
        self.assertIn("--async-aware", cmd)
        self.assertEqual(cmd[cmd.index("--async-mode") + 1], "all")


class TestMainWiring(unittest.TestCase):
    def test_arguments_reach_the_sampler(self):
        _, fake = run_main(["--pid", "42", "--freq", "500", "--duration", "3",
                            "--mode", "cpu", "-a", "--async-aware",
                            "--async-mode", "all"])
        args, kwargs = fake.call_args
        self.assertEqual(args, (42,))
        self.assertEqual(kwargs["freq"], 500)
        self.assertEqual(kwargs["duration"], 3.0)
        self.assertEqual(kwargs["mode"], "cpu")
        self.assertTrue(kwargs["all_threads"])
        self.assertTrue(kwargs["async_aware"])
        self.assertEqual(kwargs["async_mode"], "all")

    def test_defaults_reach_the_sampler(self):
        _, fake = run_main(["--pid", "7"])
        kwargs = fake.call_args.kwargs
        self.assertEqual((kwargs["freq"], kwargs["mode"]), (1000, "wall"))
        self.assertFalse(kwargs["all_threads"])
        self.assertFalse(kwargs["async_aware"])

    def test_every_mode_is_passed_through(self):
        for mode in ALL_MODES:
            with self.subTest(mode=mode):
                _, fake = run_main(["--pid", "7", "--mode", mode])
                self.assertEqual(fake.call_args.kwargs["mode"], mode)

    def test_failure_exits_with_status_and_message(self):
        failed = {"status": "permission_denied", "lines": [],
                  "error": "ptrace_scope=2", "attempts": 1}
        with mock.patch("sampler.cli.safe_attach_and_sample", return_value=failed):
            with self.assertRaises(SystemExit) as ctx:
                cli.main(["--pid", "7"])
        self.assertIn("permission_denied", str(ctx.exception.code))
        self.assertIn("ptrace_scope=2", str(ctx.exception.code))


class TestOutputFormats(unittest.TestCase):
    def test_json_is_default(self):
        out, _ = run_main(["--pid", "9", "--mode", "gil"])
        payload = json.loads(out)
        self.assertEqual(payload["pid"], 9)
        self.assertEqual(payload["mode"], "gil")
        self.assertEqual(len(payload["samples"]), 2)
        self.assertIn("summary", payload)

    def test_folded_format(self):
        out, _ = run_main(["--pid", "9", "--format", "folded"])
        self.assertEqual(sorted(out.strip().splitlines()), ["a;b 3", "c 1"])

    def test_ndjson_format(self):
        out, _ = run_main(["--pid", "9", "--format", "ndjson"])
        lines = [json.loads(line) for line in out.strip().splitlines()]
        self.assertEqual(lines[0]["type"], "batch")
        self.assertEqual(lines[0]["pid"], 9)
        self.assertEqual(len(lines[0]["samples"]), 2)

    def test_empty_result_is_handled(self):
        out, _ = run_main(["--pid", "9"], result=ok_result([]))
        self.assertEqual(json.loads(out)["samples"], [])


class TestValidation(unittest.TestCase):
    def test_bad_numbers_exit(self):
        bad_args = (["--pid", "0"], ["--pid", "-3"], ["--pid", "5", "--freq", "0"],
                    ["--pid", "5", "--duration", "0"], ["--pid", "abc"], [])
        for argv in bad_args:
            with self.subTest(argv=argv):
                with contextlib.redirect_stderr(io.StringIO()):
                    with self.assertRaises(SystemExit):
                        cli.parse_args(argv)


if __name__ == "__main__":
    unittest.main()