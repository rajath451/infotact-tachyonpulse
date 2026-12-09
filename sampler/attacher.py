"""External PID attachment wrapper around Tachyon (profiling.sampling)."""
import subprocess
import sys
import tempfile
from pathlib import Path

from sampler.permissions import PermissionCheckError, check_permissions
from sampler.modes import DEFAULT_MODE, mode_flags

# Flag names live here so they are easy to fix if Python 3.15 changes them.
# Verify with: python3.15 -m profiling.sampling attach --help
FLAG_DURATION = "-d"
FLAG_RATE = "-r"
FLAG_COLLAPSED = "--collapsed"
FLAG_OUTPUT = "-o"


class AttachError(Exception):
    """Raised when attaching to or sampling the target fails."""


def build_command(pid, freq, duration, output_path, python_exe=None,
                  mode=DEFAULT_MODE, all_threads=False):

    """Build the Tachyon attach command line (no target edits needed)."""
    return [
        python_exe or sys.executable,
        "-m", "profiling.sampling", "attach",
        FLAG_RATE, f"{freq}hz",
        FLAG_DURATION, str(int(duration)),
        FLAG_COLLAPSED,
        FLAG_OUTPUT, str(output_path),
        *mode_flags(mode, all_threads),
str(pid),
    ]

def attach_and_sample(pid, freq=1000, duration=10.0, python_exe=None,
                      mode=DEFAULT_MODE, all_threads=False):

    """Attach to `pid`, sample it, and return raw folded stack lines.

    Each line looks like: "frame_a;frame_b;frame_c 12"
    """
    # 1. Permission checks first (clear errors instead of cryptic crashes).
    try:
        for warning in check_permissions(pid):
            print(f"[warn] {warning}", file=sys.stderr)
    except PermissionCheckError as exc:
        raise AttachError(str(exc)) from exc

    # 2. Run Tachyon as an external process.
    with tempfile.TemporaryDirectory() as tmp:
        out_file = Path(tmp) / "samples.collapsed"
                cmd = build_command(pid, freq, duration, out_file, python_exe,
                            mode, all_threads)
        try:
            result = subprocess.run(
                cmd, capture_output=True, text=True, timeout=duration + 30
            )
        except FileNotFoundError as exc:
            raise AttachError(
                "Python 3.15 not found. Pass python_exe='python3.15'."
            ) from exc
        except subprocess.TimeoutExpired as exc:
            raise AttachError("Sampling timed out.") from exc

        if result.returncode != 0:
            raise AttachError(
                f"Tachyon failed (exit {result.returncode}): {result.stderr.strip()}"
            )

        if not out_file.exists():
            raise AttachError(
                "Tachyon finished but produced no output. "
                "The target may have exited during sampling."
            )

        lines = [ln for ln in out_file.read_text().splitlines() if ln.strip()]

    return lines