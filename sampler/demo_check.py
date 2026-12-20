"""Acceptance Gate 1 helper: confirm a blocking call shows up in live samples."""
import argparse
import json

from sampler.formatter import KEY_COUNT, KEY_SAMPLES, KEY_STACK, build_payload
from sampler.safe_attach import STATUS_OK, safe_attach_and_sample


def find_hits(records, marker):
    """Return records whose stack contains `marker` (case-insensitive)."""
    marker = marker.lower()
    return [r for r in records if marker in r[KEY_STACK].lower()]


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="demo-check",
        description="Sample a live process and check that a blocking call is pinpointed.",
    )
    parser.add_argument("--pid", type=int, required=True)
    parser.add_argument("--duration", type=float, default=10.0)
    parser.add_argument("--freq", type=int, default=1000)
    parser.add_argument("--marker", default="sleep",
                        help="Text to look for in stacks (default: sleep)")
    parser.add_argument("--mode", default="wall",
                        help="Use wall: sleeping threads are NOT on CPU (default: wall)")
    args = parser.parse_args(argv)

    result = safe_attach_and_sample(
        args.pid, freq=args.freq, duration=args.duration,
        mode=args.mode, all_threads=True, async_aware=True,
    )
    if result["status"] != STATUS_OK:
        raise SystemExit(f"Error [{result['status']}]: {result['error']}")

    payload = build_payload(args.pid, args.mode, args.freq, result["lines"])
    records = payload[KEY_SAMPLES]
    total = sum(r[KEY_COUNT] for r in records)
    hits = find_hits(records, args.marker)
    hit_total = sum(r[KEY_COUNT] for r in hits)

    print(f"Total samples: {total}")
    print(f"Samples containing '{args.marker}': {hit_total}")
    if total:
        print(f"Share: {100 * hit_total / total:.1f}%")
    for r in hits[:3]:
        print(f"  {r[KEY_COUNT]:>6}  {r[KEY_STACK]}")

    if hits:
        print("PASS: blocking call pinpointed without modifying target code.")
    else:
        print("FAIL: marker not found. Try --mode wall or another --marker.")
        raise SystemExit(1)


if __name__ == "__main__":
    main()
