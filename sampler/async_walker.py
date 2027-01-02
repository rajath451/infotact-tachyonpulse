"""Async stack helpers: task chains, recursion collapse, torn-stack handling."""

DEFAULT_MAX_DEPTH = 200
DEFAULT_MIN_REPEAT = 3
# Frames in these files mean "event loop machinery", not user code.
IGNORED_BLOCKER_FILES = ("asyncio", "selectors")


def valid_frame(frame):
    """A usable frame has a file, a function name and a positive line number."""
    return (bool(frame.get("file")) and bool(frame.get("function"))
            and (frame.get("line") or 0) > 0)


def clean_frames(frames):
    """Drop broken frames (common in torn stacks). Returns (kept, dropped_count)."""
    kept = [f for f in frames if valid_frame(f)]
    return kept, len(frames) - len(kept)


def collapse_recursion(frames, min_repeat=DEFAULT_MIN_REPEAT):
    """Merge runs of identical consecutive frames into one frame with 'repeat'."""
    if min_repeat < 2:
        raise ValueError("min_repeat must be at least 2")
    out = []
    i = 0
    while i < len(frames):
        key = (frames[i]["file"], frames[i]["line"],
               frames[i]["function"], frames[i].get("task_index", 0))
        j = i
        while j < len(frames) and (frames[j]["file"], frames[j]["line"],
                                   frames[j]["function"],
                                   frames[j].get("task_index", 0)) == key:
            j += 1
        run = j - i
        if run >= min_repeat:
            merged = dict(frames[i])
            merged["repeat"] = run
            out.append(merged)
        else:
            out.extend(frames[i:j])
        i = j
    return out


def truncate_frames(frames, max_depth=DEFAULT_MAX_DEPTH):
    """Keep the oldest and newest frames of a very deep stack.

    The newest frames (the end of the list) are where the thread is stuck, so
    they are always kept. Returns (frames, omitted_count).
    """
    if max_depth < 2:
        raise ValueError("max_depth must be at least 2")
    if len(frames) <= max_depth:
        return list(frames), 0
    head = max_depth // 2
    tail = max_depth - head
    return frames[:head] + frames[-tail:], len(frames) - max_depth


def split_task_chains(frames):
    """Group frames by task_index into await chains, oldest call first."""
    grouped = {}
    for frame in frames:
        grouped.setdefault(frame.get("task_index", 0), []).append(frame)
    return [
        {
            "task_index": index,
            "frames": chain,
            "await_chain": " -> ".join(f["function"] for f in chain),
            "current": chain[-1],
        }
        for index, chain in sorted(grouped.items())
    ]


def walk_thread(thread, max_depth=DEFAULT_MAX_DEPTH, min_repeat=DEFAULT_MIN_REPEAT):
    """Async view of one thread dict from hang_formatter. Never raises on odd input."""
    original = thread.get("frames") or []
    kept, dropped = clean_frames(original)
    kept = collapse_recursion(kept, min_repeat)
    kept, omitted = truncate_frames(kept, max_depth)
    return {
        "thread_id": thread.get("thread_id"),
        "idle": bool(thread.get("idle")),
        "has_gil": bool(thread.get("has_gil")),
        "dropped_frames": dropped,
        "omitted_frames": omitted,
        "possibly_torn": dropped > 0 or not original,
        "chains": split_task_chains(kept),
        "current": kept[-1] if kept else None,
    }


def _touches_event_loop(view):
    return any("asyncio" in f["file"].lower()
               for chain in view["chains"] for f in chain["frames"])


def blocker_candidates(views):
    """Threads running the asyncio loop whose current frame is NOT loop machinery.

    A loop parked in select() ends in selectors.py and is ignored. A loop stuck
    in user code (for example a time.sleep inside an async def) is listed.
    This is a candidate list to investigate, not proof of a blocker.
    """
    found = []
    for view in views:
        current = view["current"]
        if not current or not _touches_event_loop(view):
            continue
        if any(name in current["file"].lower() for name in IGNORED_BLOCKER_FILES):
            continue
        found.append({
            "thread_id": view["thread_id"],
            "function": current["function"],
            "file": current["file"],
            "line": current["line"],
        })
    return found


def walk_threads(threads, max_depth=DEFAULT_MAX_DEPTH, min_repeat=DEFAULT_MIN_REPEAT):
    """Async view of all threads plus a small summary."""
    views = [walk_thread(t, max_depth, min_repeat) for t in threads]
    return {
        "threads": views,
        "summary": {
            "threads_walked": len(views),
            "chains_total": sum(len(v["chains"]) for v in views),
            "possibly_torn_threads": sum(v["possibly_torn"] for v in views),
            "blocker_candidates": blocker_candidates(views),
        },
    }