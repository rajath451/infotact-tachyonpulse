"""One-shot hang dump: thread + asyncio coroutine stacks saved to a file (FR-08)."""
import argparse
import json
import os
import sys
import time

from sampler.dumper import DumpError, dump_stacks

DEFAULT_OUT_DIR = "hang_dumps"


class HangDumpError(Exception):
    """Raised when a hang dump could not be captured or saved."""


def build_record(pid, url, failures, text, timestamp, async_aware=True, warnings=None):
    """Build the JSON record that is saved for one hang."""
    return {
        "type": "hang_dump",
        "pid": pid,
        "url": url,
        "timestamp": timestamp,
        "failures": failures,
        "all_threads": True,
        "async_aware": async_aware,
        "warnings": list(warnings or []),
        "dump": text,
    }


def unique_path(out_dir, pid, timestamp):
    """hang_<pid>_<time>.json, with a suffix if the name already exists."""
    base = os.path.join(out_dir, f"hang_{pid}_{int(timestamp)}")
    path = base + ".json"
    n = 1
    while os.path.exists(path):
        path = f"{base}_{n}.json"
        n += 1
    return path


def write_hang_dump(record, out_dir=DEFAULT_OUT_DIR):
    """Save a record atomically (temp file, then rename). Returns the path."""
    try:
        os.makedirs(out_dir, exist_ok=True)
        path = unique_path(out_dir, record["pid"], record["timestamp"])
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(record, fh, indent=2)
        os.replace(tmp, path)
    except OSError as exc:
        raise HangDumpError(f"Could not save hang dump: {exc}") from exc
    return path


def capture_hang_dump(pid, url="", failures=0, out_dir=DEFAULT_OUT_DIR,
                      dump_fn=dump_stacks, clock_fn=time.time):
    """Take a one-shot dump of all threads and asyncio tasks and save it.

    If the async-aware dump fails, falls back to a threads-only dump and
    records a warning. Returns (path, record). Raises HangDumpError only if
    nothing could be captured or saved.
    """
    timestamp = clock_fn()
    warnings = []
    async_aware = True
    try:
        text = dump_fn(pid, all_threads=True, async_aware=True, async_mode="all")
    except DumpError as first_error:
        warnings.append(f"async-aware dump failed, used threads only: {first_error}")
        async_aware = False
        try:
            text = dump_fn(pid, all_threads=True, async_aware=False)
        except DumpError as exc:
            raise HangDumpError(f"Hang dump failed: {exc}") from exc

    record = build_record(pid, url, failures, text, timestamp, async_aware, warnings)
    path = write_hang_dump(record, out_dir)
    return path, record


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="tachyonpulse-hang-dump",
        description="Take a one-shot thread and coroutine hang dump of a process.",
    )
    parser.add_argument("--pid", type=int, required=True)
    parser.add_argument("--url", default="", help="Health URL that timed out (optional)")
    parser.add_argument("--out-dir", default=DEFAULT_OUT_DIR)
    args = parser.parse_args(argv)
    if args.pid <= 0:
        parser.error("--pid must be a positive integer")
    try:
        path, record = capture_hang_dump(args.pid, args.url, 0, args.out_dir)
    except HangDumpError as exc:
        raise SystemExit(f"Error: {exc}")
    for warning in record["warnings"]:
        print(f"[warn] {warning}", file=sys.stderr)
    print(path)


if __name__ == "__main__":
    main()