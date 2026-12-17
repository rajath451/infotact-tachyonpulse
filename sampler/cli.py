"""Command-line interface for the TachyonPulse sampler."""
import argparse
import json

from sampler.safe_attach import STATUS_OK, safe_attach_and_sample
from sampler.formatter import build_payload
from sampler.modes import DEFAULT_MODE, SamplingMode


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="tachyonpulse-sampler",
        description="Attach to a running Python 3.15 process by PID and sample its stacks.",
    )
    parser.add_argument("--pid", type=int, required=True, help="Target process ID")
    parser.add_argument("--freq", type=int, default=1000, help="Sampling frequency in Hz (default: 1000)")
    parser.add_argument("--duration", type=float, default=10.0, help="Sampling duration in seconds (default: 10)")
    parser.add_argument("--mode", choices=[m.value for m in SamplingMode],
                        default=DEFAULT_MODE.value, help="Sampling mode (default: wall)")
    parser.add_argument("-a", "--all-threads", action="store_true",
                        help="Capture all OS threads, not just the main thread")
    parser.add_argument("--async-aware", action="store_true",
                        help="Reconstruct asyncio task await chains")
    parser.add_argument("--async-mode", choices=["running", "all"], default="running",
                        help="Which tasks to include with --async-aware (default: running)")
    return parser


def parse_args(argv=None):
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
    args = parse_args(argv)
    try:
        lines = attach_and_sample(
            args.pid, args.freq, args.duration,
            mode=args.mode, all_threads=args.all_threads,
            async_aware=args.async_aware, async_mode=args.async_mode,
        )
    except AttachError as exc:
        raise SystemExit(f"Error: {exc}")
    payload = build_payload(args.pid, args.mode, args.freq, lines)
    print(json.dumps(payload, indent=2))


if __name__ == "__main__":
    main()