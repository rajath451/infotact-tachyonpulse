"""Tests for Dec 15 security_guard: ptrace_scope checks, safe detach, and secret stripping."""

from __future__ import annotations

from pathlib import Path
import sys
import tempfile
import unittest

from aggregator.security_guard import (
    SecurityGuardError,
    check_ptrace_scope,
    ensure_attach_allowed,
    extract_safe_frame_labels,
    safe_detach_hook,
    strip_local_variables,
)
from sampler.blocker_hook import CoroBlockerHook


class TestSecurityGuard(unittest.IsolatedAsyncioTestCase):
    """Validates NFR-05 privacy stripping, ptrace_scope verdicts, and safe hook detachment."""

    def test_ptrace_scope_policies_and_strict_enforcement(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            scope_file = Path(tmp_dir) / "ptrace_scope"

            scope_file.write_text("0\n", encoding="utf-8")
            v0 = check_ptrace_scope(pid=1234, ptrace_path=scope_file)
            self.assertTrue(v0["allowed"])
            self.assertEqual(v0["ptrace_scope"], 0)

            scope_file.write_text("1\n", encoding="utf-8")
            v1_child = check_ptrace_scope(pid=1234, ptrace_path=scope_file, is_descendant=True)
            v1_stranger = check_ptrace_scope(
                pid=1234, ptrace_path=scope_file, is_privileged=False, is_descendant=False
            )
            self.assertTrue(v1_child["allowed"])
            self.assertFalse(v1_stranger["allowed"])

            scope_file.write_text("2\n", encoding="utf-8")
            v2_non_root = check_ptrace_scope(pid=1234, ptrace_path=scope_file, is_privileged=False)
            v2_root = check_ptrace_scope(pid=1234, ptrace_path=scope_file, is_privileged=True)
            self.assertFalse(v2_non_root["allowed"])
            self.assertTrue(v2_root["allowed"])

            scope_file.write_text("3\n", encoding="utf-8")
            with self.assertRaises(SecurityGuardError):
                ensure_attach_allowed(pid=1234, ptrace_path=scope_file, is_privileged=True)

            # Missing ptrace_scope file falls back cleanly without crashing.
            missing = check_ptrace_scope(pid=1234, ptrace_path=Path(tmp_dir) / "missing_scope")
            self.assertTrue(missing["allowed"])
            self.assertIsNone(missing["ptrace_scope"])

    def test_strip_local_variables_and_redact_inline_secrets(self) -> None:
        raw_payload = {
            "type": "hang_snapshot",
            "pid": 4242,
            "f_locals": {"db_password": "super_secret_value"},
            "local_vars": {"jwt": "xyz"},
            "threads": [
                {
                    "thread_id": 1,
                    "frames": ["auth.py:login:20"],
                    "api_key": "sk-live-secret-123",
                    "locals": {"pin": "9999"},
                }
            ],
            "message": "Auth failed with password=my_secret_pw token=tok_abc123",
        }
        sanitized = strip_local_variables(raw_payload)
        self.assertNotIn("f_locals", sanitized)
        self.assertNotIn("local_vars", sanitized)
        self.assertNotIn("api_key", sanitized["threads"][0])
        self.assertNotIn("locals", sanitized["threads"][0])
        self.assertNotIn("super_secret_value", str(sanitized))
        self.assertNotIn("my_secret_pw", sanitized["message"])
        self.assertNotIn("tok_abc123", sanitized["message"])
        self.assertIn("[REDACTED]", sanitized["message"])
        # Original caller dict stays unmutated.
        self.assertIn("f_locals", raw_payload)

    def test_extract_safe_frame_labels_omits_frame_locals(self) -> None:
        secret_var = "DO_NOT_LEAK_THIS_SECRET"  # noqa: F841 - intentionally in frame locals
        frame = sys._getframe()
        labels = extract_safe_frame_labels([frame, "app.py:check token=secret999"])
        self.assertEqual(len(labels), 2)
        self.assertIn("test_security_guard.py:test_extract_safe_frame_labels_omits_frame_locals", labels[0])
        self.assertNotIn("DO_NOT_LEAK_THIS_SECRET", labels[0])
        self.assertNotIn("secret999", labels[1])

    async def test_safe_detach_hook_cleans_up_live_and_faulty_hooks(self) -> None:
        hook = CoroBlockerHook(pid=7777)
        hook.start()
        res = await safe_detach_hook(hook, sweep_monitoring_tools=True)
        self.assertTrue(res["detached"])
        self.assertEqual(res["errors"], [])
        self.assertTrue(all(sys.monitoring.get_tool(tid) != "tachyonpulse_blocker_hook" for tid in (1, 2, 3, 4, 5)))

        class BrokenHook:
            def stop(self) -> None:
                raise RuntimeError("Detach error during shutdown")

        fault_res = await safe_detach_hook(BrokenHook(), sweep_monitoring_tools=True)
        self.assertFalse(fault_res["detached"])
        self.assertEqual(len(fault_res["errors"]), 1)
        self.assertIn("RuntimeError", fault_res["errors"][0])


if __name__ == "__main__":
    unittest.main(verbosity=2)
