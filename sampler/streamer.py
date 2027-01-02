"""Continuous windowed sampling: emits NDJSON batches every N seconds."""
import argparse
import json
import sys

from sampler.formatter import to_records
from sampler.safe_attach import STATUS_OK, safe_attach_and_sample
from sampler.serializer import write_stream

STATUS_STOPPED = "stopped"
STATUS_READER_CLOSED = "reader_closed"


def emit_window_end(out, window_no, pid, stacks):
    """Write a marker line so the reader knows one window is complete."""
    line = json.dumps(
        {"type": "window_end", "window": window_no, "pid": pid, "stacks": stacks},
        separators=(",", ":"),
    )
    out.write(line + "\n")
    out.flush()


def stream_windows(pid, out, window=2, freq=1000, max_windows=None,
                   sample_fn=safe_attach_and_sample, **kwargs):
    """Sample `pid` in repeated windows and write NDJSON to `out`.

    Returns {"status": ..., "error": ..., "windows": n}. Never raises.
    Stops when the target exits, permission is denied, the reader closes
    the pipe, or the user presses Ctrl+C.
    """
    window_no = 0
    try:
        while max_windows is None or window_no < max_windows:
            result = sample_fn(pid, freq=freq, duration=window, **kwargs)
            if result["status"] != STATUS_OK:
                return {"status": result["status"], "error": result["error"],
                        "windows": window_no}
            records = to_records(result["lines"])
            write_stream(records, out, pid=pid)
            emit_window_end(out, window_no, pid, len(records))
            window_no += 1
    except BrokenPipeError:
        return {"status": STATUS_READER_CLOSED, "error": None, "windows": window_no}
    except KeyboardInterrupt:
        return {"status": STATUS_STOPPED, "error": None, "windows": window_no}
    return {"status": STATUS_OK, "error": None, "windows": window_no}


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="tachyonpulse-stream",
        description="Continuously sample a Python 3.15 process and stream NDJSON.",
    )
    parser.add_argument("--pid", type=int, required=True)
    parser.add_argument("--window", type=int, default=2, help="Window seconds (default: 2)")
    parser.add_argument("--freq", type=int, default=1000)
    parser.add_argument("--mode", default="wall")
    parser.add_argument("-a", "--all-threads", action="store_true")
    parser.add_argument("--async-aware", action="store_true")
    parser.add_argument("--max-windows", type=int, default=None,
                        help="Stop after N windows (default: run until Ctrl+C)")
    args = parser.parse_args(argv)
    if args.pid <= 0 or args.window <= 0 or args.freq <= 0:
        parser.error("--pid, --window and --freq must be greater than 0")

    result = stream_windows(
        args.pid, sys.stdout, window=args.window, freq=args.freq,
        max_windows=args.max_windows, mode=args.mode,
        all_threads=args.all_threads, async_aware=args.async_aware,
    )
    print(f"[stream] {result['status']} after {result['windows']} window(s)", file=sys.stderr)
    if result["error"]:
        print(f"[stream] error: {result['error']}", file=sys.stderr)
        raise SystemExit(1)


if __name__ == "__main__":
    main()