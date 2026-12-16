"""Pre-attachment OS permission checks for the TachyonPulse sampler."""
import os
import sys
from pathlib import Path

PTRACE_SCOPE_FILE = Path("/proc/sys/kernel/yama/ptrace_scope")
CAP_SYS_PTRACE = 19


class PermissionCheckError(Exception):
    """Raised when we cannot safely attach to the target process."""


def read_ptrace_scope():
    """Return the Yama ptrace_scope value (0-3), or None if unavailable."""
    try:
        return int(PTRACE_SCOPE_FILE.read_text().strip())
    except (OSError, ValueError):
        return None


def has_cap_sys_ptrace():
    """True if this process has the CAP_SYS_PTRACE capability."""
    try:
        for line in Path("/proc/self/status").read_text().splitlines():
            if line.startswith("CapEff:"):
                return bool((int(line.split()[1], 16) >> CAP_SYS_PTRACE) & 1)
    except (OSError, ValueError):
        pass
    return False


def _is_descendant(pid, ancestor):
    """True if `pid` is a child/grandchild of `ancestor` (needed for scope 1)."""
    current = pid
    while current > 1:
        try:
            stat = Path(f"/proc/{current}/stat").read_text()
            current = int(stat.rsplit(")", 1)[1].split()[1])  # parent pid
        except (OSError, ValueError, IndexError):
            return False
        if current == ancestor:
            return True
    return False


def check_permissions(pid):
    """Validate that we may attach to `pid`.

    Returns a list of warning strings on success.
    Raises PermissionCheckError with a clear message on failure.
    """
    warnings = []

    if not sys.platform.startswith("linux"):
        warnings.append(
            f"Detailed permission checks are Linux-only; skipped on {sys.platform}."
        )
        return warnings

    # 1. Does the process exist?
    proc_dir = Path(f"/proc/{pid}")
    if not proc_dir.exists():
        raise PermissionCheckError(f"Process {pid} does not exist (it may have exited).")

    # 2. Root or CAP_SYS_PTRACE can attach to anything.
    if os.geteuid() == 0 or has_cap_sys_ptrace():
        return warnings

    # 3. Same user?
    target_uid = proc_dir.stat().st_uid
    if target_uid != os.geteuid():
        raise PermissionCheckError(
            f"Process {pid} belongs to another user (uid {target_uid}). "
            "Re-run with sudo or as the same user."
        )

    # 4. Yama ptrace_scope rules.
    scope = read_ptrace_scope()
    if scope == 3:
        raise PermissionCheckError(
            "ptrace_scope=3: ptrace is disabled system-wide. Cannot attach."
        )
    if scope == 2:
        raise PermissionCheckError(
            "ptrace_scope=2: only admin (CAP_SYS_PTRACE) can attach. Re-run with sudo."
        )
    if scope == 1 and not _is_descendant(pid, os.getpid()):
        raise PermissionCheckError(
            "ptrace_scope=1: you can only attach to your own child processes. "
            "Re-run with sudo, or run: sudo sysctl kernel.yama.ptrace_scope=0"
        )

    # 5. Can we actually read the target's memory?
    try:
        with open(f"/proc/{pid}/mem", "rb"):
            pass
    except PermissionError:
        raise PermissionCheckError(
            f"Permission denied reading /proc/{pid}/mem. Try running with sudo."
        )
    except OSError as exc:
        raise PermissionCheckError(f"Cannot read memory of process {pid}: {exc}")

    return warnings