"""Command-line interface for the TachyonPulse sampler."""
import argparse


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="tachyonpulse-sampler",
        description="Attach to a running Python 3.15 process by PID and sample its stacks.",
    )
    parser.add_argument("--pid", type=int, required=True, help="Target process ID")
    parser.add_argument("--freq", type=int, default=1000, help="Sampling frequency in Hz (default: 1000)")
    parser.add_argument("--duration", type=float, default=10.0, help="Sampling duration in seconds (default: 10)")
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