"""Command-line interface for the TachyonPulse sampler."""
import argparse

from sampler.modes import DEFAULT_MODE, SamplingMode


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="tachyonpulse-sampler",
        description="Attach to a running Python 3.15 process by PID and sample its stacks.",
    )
    parser.add_argument("--pid", type=int, required=True, help="Target process ID")
    parser.add_argument("--freq", type=int, default=1000, help="Sampling frequency in Hz (default: 1000)")
    parser.add_argument("--duration", type=float, default=10.0, help="Sampling duration in seconds (default: 10)")
    parser.add_argument(
        "--mode",
        type=str.lower,
        choices=[mode.value for mode in SamplingMode],
        default=DEFAULT_MODE.value,
        help=f"Profiling mode (default: {DEFAULT_MODE.value})",
    )
    parser.add_argument(
        "--all-threads",
        action="store_true",
        help="Sample all threads instead of the main thread only",
    )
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
    print(f"Target PID: {args.pid} | Freq: {args.freq} Hz | Duration: {args.duration}s")


if __name__ == "__main__":
    main()