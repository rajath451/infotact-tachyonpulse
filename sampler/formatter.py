"""Format raw Tachyon folded stacks into schema-ready records."""
from collections import Counter
from datetime import datetime, timezone

KEY_TYPE = "type"
KEY_STACK = "stack"
KEY_FRAMES = "frames"
KEY_COUNT = "sample_count"
KEY_KIND = "kind"
KEY_SAMPLES = "samples"
KEY_SUMMARY = "summary"
KEY_PID = "pid"
KEY_MODE = "mode"
KEY_FREQ = "freq_hz"
KEY_TIMESTAMP = "timestamp"

KIND_THREAD = "thread"
KIND_TASK = "task"

# Substrings that mark a frame as part of an asyncio task chain.
ASYNC_MARKERS = ("<task>", "Task-", "asyncio.", "asyncio/")


def _utc_timestamp() -> str:
    """Return the current UTC timestamp in ISO 8601 format."""
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def parse_folded_line(line):
    """Parse 'frame_a;frame_b;frame_c 12' into ('frame_a;frame_b;frame_c', 12).

    Returns None for blank or malformed lines instead of crashing.
    """
    line = line.strip()
    if not line:
        return None
    stack, sep, count_text = line.rpartition(" ")
    if not sep or not stack:
        return None
    try:
        count = int(count_text)
    except ValueError:
        return None
    if count <= 0:
        return None
    return stack, count


def classify_stack(stack):
    """Return 'task' if the stack looks like an asyncio task chain, else 'thread'."""
    for frame in stack.split(";"):
        if any(marker in frame for marker in ASYNC_MARKERS):
            return KIND_TASK
    return KIND_THREAD


def merge_stacks(lines):
    """Merge duplicate stacks by summing their counts."""
    totals = Counter()
    for line in lines:
        parsed = parse_folded_line(line)
        if parsed:
            stack, count = parsed
            totals[stack] += count
    return totals


def to_records(lines):
    """Turn raw folded lines into tagged records, busiest stack first."""
    totals = merge_stacks(lines)
    return [
        {
            KEY_STACK: stack,
            KEY_FRAMES: stack.split(";"),
            KEY_COUNT: count,
            KEY_KIND: classify_stack(stack),
        }
        for stack, count in totals.most_common()
    ]


def to_folded_stack_records(pid, mode, lines):
    """Format raw folded lines into ``folded_stack`` records matching docs/schema.json."""
    totals = merge_stacks(lines)
    mode_value = str(getattr(mode, "value", mode))
    timestamp = _utc_timestamp()
    return [
        {
            KEY_TYPE: "folded_stack",
            KEY_TIMESTAMP: timestamp,
            KEY_PID: int(pid),
            KEY_MODE: mode_value,
            KEY_FRAMES: stack.split(";"),
            KEY_COUNT: count,
        }
        for stack, count in totals.most_common()
    ]


def split_by_kind(records):
    """Return (thread_records, task_records)."""
    threads = [r for r in records if r[KEY_KIND] == KIND_THREAD]
    tasks = [r for r in records if r[KEY_KIND] == KIND_TASK]
    return threads, tasks


def summarize(records):
    """Total sample counts per kind."""
    threads, tasks = split_by_kind(records)
    return {
        "thread_samples": sum(r[KEY_COUNT] for r in threads),
        "task_samples": sum(r[KEY_COUNT] for r in tasks),
    }


def build_payload(pid, mode, freq, lines):
    """Build the full message for one sampling run."""
    records = to_records(lines)
    return {
        KEY_PID: pid,
        KEY_MODE: str(getattr(mode, "value", mode)),
        KEY_FREQ: freq,
        KEY_TIMESTAMP: _utc_timestamp(),
        KEY_SUMMARY: summarize(records),
        KEY_SAMPLES: records,
    }


def to_folded_text(records):
    """Convert records back to 'a;b;c 12' lines (for the Rust aggregator)."""
    return "\n".join(f"{r[KEY_STACK]} {r[KEY_COUNT]}" for r in records)
