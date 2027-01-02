"""Serialize samples for streaming into the Rust aggregator."""
import json

from sampler.formatter import KEY_COUNT, KEY_FRAMES, KEY_SAMPLES, KEY_STACK

DEFAULT_BATCH_SIZE = 1000


def sanitize_frame(frame):
    """Make a frame safe for folded format: no ';' and no line breaks."""
    return " ".join(str(frame).replace(";", ":").split())


def stack_to_line(frames, count):
    """Build one folded line: 'frame_a;frame_b 12'."""
    return f"{';'.join(sanitize_frame(f) for f in frames)} {int(count)}"


def encode_folded(records):
    """Records -> folded text lines, one stack per line."""
    return "\n".join(
        stack_to_line(r[KEY_FRAMES], r[KEY_COUNT]) for r in records
    )


def encode_batches(records, pid=None, batch_size=DEFAULT_BATCH_SIZE):
    """Yield NDJSON strings, one batch per line (no trailing newline).

    Batch shape: {"type": "batch", "seq": 0, "pid": 123,
                  "samples": [["a;b;c", 12], ...]}
    Compact [stack, count] pairs keep messages small and fast to parse.
    """
    if batch_size <= 0:
        raise ValueError("batch_size must be greater than 0")
    seq = 0
    for start in range(0, len(records), batch_size):
        chunk = records[start:start + batch_size]
        batch = {
            "type": "batch",
            "seq": seq,
            "pid": pid,
            "samples": [[r[KEY_STACK], r[KEY_COUNT]] for r in chunk],
        }
        yield json.dumps(batch, separators=(",", ":"))
        seq += 1


def write_stream(records, out, pid=None, batch_size=DEFAULT_BATCH_SIZE):
    """Write NDJSON batches to a file-like object (file, stdout, pipe).

    Returns the number of batches written. Flushes after each batch so the
    reader sees data immediately. A closed pipe stops quietly instead of crashing.
    """
    written = 0
    for line in encode_batches(records, pid, batch_size):
        try:
            out.write(line + "\n")
            out.flush()
        except BrokenPipeError:
            break
        written += 1
    return written


def decode_batch(line):
    """Parse one NDJSON line back into a batch dict."""
    batch = json.loads(line)
    if batch.get("type") != "batch" or "samples" not in batch:
        raise ValueError("Not a valid batch line")
    return batch


def decode_stream(lines, strict=False):
    """Parse NDJSON lines into (stack, count) pairs.

    Always skips blank lines and window_end/stream_end markers. Unless strict=True
    it also skips malformed or truncated lines, which happen when a stream is
    cut off mid-write.
    """
    pairs = []
    for line in lines:
        if not line.strip():
            continue
        try:
            obj = json.loads(line)
        except json.JSONDecodeError:
            if strict:
                raise ValueError("Malformed JSON line in stream")
            continue
        if not isinstance(obj, dict):
            if strict:
                raise ValueError("Stream line is not a JSON object")
            continue
        if obj.get("type") in ("window_end", "stream_end"):
            continue
        if obj.get("type") != "batch" or not isinstance(obj.get("samples"), list):
            if strict:
                raise ValueError("Not a valid batch line")
            continue
        for item in obj["samples"]:
            try:
                stack, count = item
            except (TypeError, ValueError):
                if strict:
                    raise ValueError("Bad sample entry in batch")
                continue
            pairs.append((stack, count))
    return pairs