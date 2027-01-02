"""Safety tests: no target edits (NFR-02), permission handling and privacy (NFR-05)."""
import glob
import os
import re
import sys
import tempfile
import unittest
from unittest import mock

import sampler
from sampler.attacher import build_command
from sampler.dumper import DumpError, build_dump_command, dump_stacks
from sampler.hang_dumper import HangDumpError, build_record, capture_hang_dump
from sampler.permissions import PermissionCheckError, check_permissions
from sampler.safe_attach import process_alive

IS_LINUX_USER = sys.platform.startswith("linux") and os.geteuid() != 0


def fake_run_result(stdout="dump text", returncode=0, stderr=""):
    return mock.Mock(stdout=stdout, returncode=returncode, stderr=stderr)


class TestNoTargetEdits(unittest.TestCase):
    """NFR-02: only read-only external commands, no signals, no code injection."""

    def test_dump_command_is_read_only(self):
        cmd = build_dump_command(77, async_aware=True, python_exe="python3.15")
        self.assertEqual(cmd[:4], ["python3.15", "-m", "profiling.sampling", "dump"])
        self.assertNotIn("run", cmd)         # 'run' would start a new process
        self.assertNotIn("--blocking", cmd)  # would pause the target's threads
        self.assertEqual(cmd[-1], "77")

    def test_attach_command_never_uses_run(self):
        cmd = build_command(77, 1000, 5, "/tmp/out", python_exe="python3.15")
        self.assertIn("attach", cmd)
        self.assertNotIn("run", cmd)
        self.assertEqual(cmd[-1], "77")

    @mock.patch("sampler.dumper.subprocess.run")
    @mock.patch("sampler.dumper.check_permissions", return_value=[])
    def test_dump_uses_plain_argument_list_without_shell(self, perms, run):
        run.return_value = fake_run_result()
        self.assertEqual(dump_stacks(77), "dump text")
        args, kwargs = run.call_args
        self.assertIsInstance(args[0], list)
        self.assertIsNot(kwargs.get("shell"), True)

    def test_source_has_no_dangerous_signals(self):
        pkg_dir = os.path.dirname(sampler.__file__)
        files = glob.glob(os.path.join(pkg_dir, "*.py"))
        self.assertTrue(files)
        for path in files:
            with open(path, encoding="utf-8") as fh:
                source = fh.read()
            for call in re.findall(r"os\.kill\(([^)]*)\)", source):
                self.assertTrue(
                    call.replace(" ", "").endswith(",0"),
                    f"{path}: os.kill({call}) must only use signal 0",
                )
            for word in ("SIGKILL", "SIGSTOP", "SIGTERM", "SIGSEGV"):
                self.assertNotIn(word, source, f"{path} mentions {word}")


@unittest.skipIf(sys.platform == "win32", "process_alive skips the signal check on Windows")
class TestProcessAlive(unittest.TestCase):
    @mock.patch("sampler.safe_attach.os.kill")
    def test_uses_signal_zero_only(self, kill):
        self.assertTrue(process_alive(123))
        kill.assert_called_once_with(123, 0)

    @mock.patch("sampler.safe_attach.os.kill", side_effect=ProcessLookupError)
    def test_missing_process(self, kill):
        self.assertFalse(process_alive(123))

    @mock.patch("sampler.safe_attach.os.kill", side_effect=PermissionError)
    def test_other_users_process_counts_as_alive(self, kill):
        self.assertTrue(process_alive(123))


class TestDumpErrorHandling(unittest.TestCase):
    @mock.patch("sampler.dumper.subprocess.run")
    @mock.patch("sampler.dumper.check_permissions",
                side_effect=PermissionCheckError("ptrace_scope=2: only admin can attach"))
    def test_permission_error_stops_before_running_anything(self, perms, run):
        with self.assertRaises(DumpError) as ctx:
            dump_stacks(77)
        self.assertIn("ptrace_scope=2", str(ctx.exception))
        run.assert_not_called()

    @mock.patch("sampler.dumper.subprocess.run", return_value=fake_run_result(
        stdout="", returncode=1, stderr="Permission denied"))
    @mock.patch("sampler.dumper.check_permissions", return_value=[])
    def test_nonzero_exit_reports_stderr(self, perms, run):
        with self.assertRaises(DumpError) as ctx:
            dump_stacks(77)
        self.assertIn("Permission denied", str(ctx.exception))

    @mock.patch("sampler.dumper.check_permissions", return_value=[])
    def test_missing_python_is_reported(self, perms):
        with mock.patch("sampler.dumper.subprocess.run", side_effect=FileNotFoundError):
            with self.assertRaises(DumpError) as ctx:
                dump_stacks(77)
        self.assertIn("Python 3.15 not found", str(ctx.exception))

    @mock.patch("sampler.dumper.check_permissions", return_value=[])
    def test_timeout_is_reported(self, perms):
        import subprocess
        err = subprocess.TimeoutExpired(cmd="x", timeout=1)
        with mock.patch("sampler.dumper.subprocess.run", side_effect=err):
            with self.assertRaises(DumpError) as ctx:
                dump_stacks(77)
        self.assertIn("timed out", str(ctx.exception))

    def test_hang_capture_reports_permission_error_and_writes_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            denied = PermissionCheckError("Permission denied reading /proc/77/mem")
            with mock.patch("sampler.dumper.check_permissions", side_effect=denied):
                with self.assertRaises(HangDumpError):
                    capture_hang_dump(77, out_dir=tmp, dump_fn=dump_stacks)
            self.assertEqual(os.listdir(tmp), [])


class TestPermissionChecks(unittest.TestCase):
    def test_non_linux_gives_warning_not_crash(self):
        with mock.patch("sampler.permissions.sys.platform", "darwin"):
            warnings = check_permissions(1)
        self.assertEqual(len(warnings), 1)
        self.assertIn("Linux-only", warnings[0])


@unittest.skipUnless(IS_LINUX_USER, "needs Linux and a non-root user")
class TestLinuxPtraceScope(unittest.TestCase):
    """Real /proc is used. Only ptrace_scope and capabilities are faked."""

    def test_missing_process(self):
        with self.assertRaises(PermissionCheckError) as ctx:
            check_permissions(99999999)
        self.assertIn("does not exist", str(ctx.exception))

    @mock.patch("sampler.permissions.has_cap_sys_ptrace", return_value=False)
    @mock.patch("sampler.permissions.read_ptrace_scope", return_value=3)
    def test_scope_3_blocks_everything(self, scope, cap):
        with self.assertRaises(PermissionCheckError) as ctx:
            check_permissions(os.getpid())
        self.assertIn("ptrace_scope=3", str(ctx.exception))

    @mock.patch("sampler.permissions.has_cap_sys_ptrace", return_value=False)
    @mock.patch("sampler.permissions.read_ptrace_scope", return_value=2)
    def test_scope_2_needs_admin(self, scope, cap):
        with self.assertRaises(PermissionCheckError) as ctx:
            check_permissions(os.getpid())
        self.assertIn("ptrace_scope=2", str(ctx.exception))
        self.assertIn("sudo", str(ctx.exception))

    @mock.patch("sampler.permissions.has_cap_sys_ptrace", return_value=False)
    @mock.patch("sampler.permissions.read_ptrace_scope", return_value=1)
    def test_scope_1_only_allows_child_processes(self, scope, cap):
        # our own pid is not a child of ourselves, so this must be refused
        with self.assertRaises(PermissionCheckError) as ctx:
            check_permissions(os.getpid())
        self.assertIn("ptrace_scope=1", str(ctx.exception))

    @mock.patch("sampler.permissions.has_cap_sys_ptrace", return_value=False)
    def test_other_users_process_is_refused(self, cap):
        other_uid = os.geteuid() + 1
        with mock.patch("sampler.permissions.os.geteuid", return_value=other_uid):
            with self.assertRaises(PermissionCheckError) as ctx:
                check_permissions(os.getpid())
        self.assertIn("another user", str(ctx.exception))


class TestPrivacy(unittest.TestCase):
    """NFR-05: frames only. No request payloads or environment secrets."""

    def test_hang_record_has_only_expected_keys(self):
        record = build_record(42, "http://x/health", 2, "dump", 1.0)
        self.assertEqual(set(record), {
            "type", "pid", "url", "timestamp", "failures",
            "all_threads", "async_aware", "warnings", "dump"})

    def test_environment_secrets_never_appear_in_record(self):
        with mock.patch.dict(os.environ, {"MY_SECRET_TOKEN": "s3cr3t-value"}):
            record = build_record(42, "http://x/health", 2, "frames only", 1.0)
        self.assertNotIn("s3cr3t-value", str(record))


if __name__ == "__main__":
    unittest.main()