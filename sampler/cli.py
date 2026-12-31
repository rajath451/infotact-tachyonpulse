"""Command-line interface for the TachyonPulse sampler.

Attach to a running Python 3.15 process by PID, sample its stacks and print
them as JSON, folded text or NDJSON. No target code changes, no restart.
"""
import argparse
import json
import sys

from sampler.config import SamplerConfig
from sampler.formatter import build_payload, to_records
from sampler.modes import ASYNC_MODES, SamplingMode
from sampler.safe_attach import STATUS_OK, safe_attach_and_sample
from sampler.serializer import encode_folded, write_stream

_DEFAULTS = SamplerConfig()

EXAMPLES = """\
examples:
  %(prog)s --pid 1234
  %(prog)s --pid 1234 --freq 500 --duration 5 --mode cpu -a
  %(prog)s --pid 1234 --async-aware --format folded
"""


def build_parser() -> argparse.ArgumentParser:
    """Build the argument parser with help text for every option."""
    parser = argparse.ArgumentParser(
        prog="tachyonpulse-sampler",
        description="Attach to a running Python 3.15 process by PID and sample "
                    "its stacks, without editing or restarting the target.",
        epilog=EXAMPLES,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--pid", type=int, required=True, metavar="PID",
                        help="process ID of the target Python 3.15 process")
    parser.add_argument("--freq", type=int, default=_DEFAULTS.freq, metavar="HZ",
                        help="sampling frequency in Hz (default: %(default)s)")
    parser.add_argument("--duration", type=float, default=_DEFAULTS.duration,
                        metavar="SECONDS",
                        help="how long to sample (default: %(default)s)")
    parser.add_argument("--mode", choices=[m.value for m in SamplingMode],
                        default=_DEFAULTS.mode,
                        help="wall = real time including waiting, cpu = only while "
                             "on CPU, gil = threads holding the GIL, exception = "
                             "threads handling an exception (default: %(default)s)")
    parser.add_argument("-a", "--all-threads", action="store_true",
                        help="capture every OS thread, not just the main thread")
    parser.add_argument("--async-aware", action="store_true",
                        help="reconstruct asyncio task await chains")
    parser.add_argument("--async-mode", choices=list(ASYNC_MODES),
                        default=_DEFAULTS.async_mode,
                        help="tasks to include with --async-aware: running = only "
                             "the task executing now, all = also suspended tasks "
                             "(default: %(default)s)")
    parser.add_argument("--format", choices=["json", "folded", "ndjson"],
                        default="json",
                        help="output format: json = full payload, folded = "
                             "'a;b;c 12' lines, ndjson = streaming batches "
                             "(default: %(default)s)")
    return parser


def parse_args(argv=None):
    """Parse and validate command-line arguments."""
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.pid <= 0:
        parser.error("--pid must be a positive integer")
    if args.freq <= 0:
        parser.error("--freq must be greater than 0")
    if args.duration <= 0:
        parser.error("--duration must be greater than 0")
    return args


def main(argv=None):
    """Run one sampling session and print the result."""
    args = parse_args(argv)
    result = safe_attach_and_sample(
        args.pid, freq=args.freq, duration=args.duration,
        mode=args.mode, all_threads=args.all_threads,
        async_aware=args.async_aware, async_mode=args.async_mode,
    )
    if result["status"] != STATUS_OK:
        raise SystemExit(
            f"Error [{result['status']}] after {result['attempts']} attempt(s): "
            f"{result['error']}"
        )
    if args.format == "json":
        payload = build_payload(args.pid, args.mode, args.freq, result["lines"])
        print(json.dumps(payload, indent=2))
        return
    records = to_records(result["lines"])
    if args.format == "folded":
        print(encode_folded(records))
    else:
        write_stream(records, sys.stdout, pid=args.pid)


if __name__ == "__main__":
    main()