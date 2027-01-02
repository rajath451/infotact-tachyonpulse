"""Benchmark the sample pipeline on synthetic data (stdlib only)."""
import argparse
import io
import random
import time

from sampler import formatter as fmt
from sampler import serializer as ser


def make_lines(n, unique=2000, depth=12, seed=1):
    """Make n folded lines drawn from `unique` distinct stacks."""
    rng = random.Random(seed)
    stacks = [
        ";".join(f"mod{rng.randrange(50)}.func{rng.randrange(200)}" for _ in range(depth))
        for _ in range(unique)
    ]
    return [f"{rng.choice(stacks)} {rng.randrange(1, 5)}" for _ in range(n)]


def timed(label, fn):
    start = time.perf_counter()
    result = fn()
    elapsed = time.perf_counter() - start
    print(f"{label:<34}{elapsed * 1000:>10.1f} ms")
    return result, elapsed


def main(argv=None):
    parser = argparse.ArgumentParser(prog="sampler-benchmark")
    parser.add_argument("--lines", type=int, default=200_000)
    parser.add_argument("--unique", type=int, default=2000)
    args = parser.parse_args(argv)

    lines = make_lines(args.lines, args.unique)
    print(f"Input: {args.lines} lines, about {args.unique} unique stacks\n")

    records, t_records = timed("to_records (full records)", lambda: fmt.to_records(lines))
    _, t_folded = timed("encode_folded (from records)", lambda: ser.encode_folded(records))
    _, t_fast = timed("lines_to_folded (fast path)", lambda: ser.lines_to_folded(lines))

    buf = io.StringIO()
    _, t_batch = timed("write_stream (ndjson batches)",
                       lambda: ser.write_stream(records, buf, pid=1))
    _, t_decode = timed("decode_stream (read back)",
                        lambda: ser.decode_stream(buf.getvalue().splitlines()))

    slow = t_records + t_folded
    print(f"\nSlow path total: {slow * 1000:.1f} ms | Fast path: {t_fast * 1000:.1f} ms")
    if t_fast > 0:
        print(f"Fast path is about {slow / t_fast:.1f}x faster")
    print(f"NDJSON size: {len(buf.getvalue()) / 1024:.0f} KB for {len(records)} unique stacks")


if __name__ == "__main__":
    main()