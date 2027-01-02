"""One-shot stack snapshot of a live Python 3.15 process (no sampling loop)."""
import argparse
import subprocess
import sys

from sampler.permissions import PermissionCheckError, check_permissions

# Verify with: python3.15 -m profiling.sampling dump --help
FLAG_ALL_THREADS = "-a"
FLAG_ASYNC_AWARE = "--async-aware"
FLAG_ASYNC_MODE = "--async-mode"


class DumpError(Exception):
    """Raised when the one-shot dump fails."""


def build_dump_command(pid, all_threads=True, async_aware=False,
                       async_mode="all", python_exe=None):
    """Build the Tachyon dump command line."""
    cmd = [python_exe or sys.executable, "-m", "profiling.sampling", "dump"]
    if all_threads and not async_aware:
        cmd.append(FLAG_ALL_THREADS)
    if async_aware:
        cmd += [FLAG_ASYNC_AWARE, FLAG_ASYNC_MODE, async_mode]
    cmd.append(str(pid))
    return cmd


def dump_stacks(pid, all_threads=True, async_aware=False,
                async_mode="all", python_exe=None, timeout=30):
    """Return a text snapshot of the target's thread (and task) stacks."""
    try:
        for warning in check_permissions(pid):
            print(f"[warn] {warning}", file=sys.stderr)
    except PermissionCheckError as exc:
        raise DumpError(str(exc)) from exc

    cmd = build_dump_command(pid, all_threads, async_aware, async_mode, python_exe)
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except FileNotFoundError as exc:
        raise DumpError("Python 3.15 not found. Pass python_exe='python3.15'.") from exc
    except subprocess.TimeoutExpired as exc:
        raise DumpError("Dump timed out (target may be frozen).") from exc

    if result.returncode != 0:
        raise DumpError(f"Dump failed (exit {result.returncode}): {result.stderr.strip()}")
    return result.stdout


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="tachyonpulse-dump",
        description="Print a one-shot stack snapshot of a running Python 3.15 process.",
    )
    parser.add_argument("--pid", type=int, required=True, help="Target process ID")
    parser.add_argument("--no-threads", action="store_true",
                        help="Only the main thread (default: all threads)")
    parser.add_argument("--async-aware", action="store_true",
                        help="Include asyncio task await chains")
    parser.add_argument("--async-mode", choices=["running", "all"], default="all",
                        help="Tasks to include with --async-aware (default: all)")
    args = parser.parse_args(argv)
    if args.pid <= 0:
        parser.error("--pid must be a positive integer")
    try:
        print(dump_stacks(args.pid, not args.no_threads,
                          args.async_aware, args.async_mode))
    except DumpError as exc:
        raise SystemExit(f"Error: {exc}")


if __name__ == "__main__":
    main()