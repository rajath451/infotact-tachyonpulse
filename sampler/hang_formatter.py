"""Turn a raw hang dump record into structured JSON for post-mortem triage."""
import argparse
import json
import os
import re

HEADER_RE = re.compile(r"^Stack dump for PID (\d+), thread (\d+)(?: \((.*)\))?:\s*$")
FRAME_RE = re.compile(r'^\s*File "(.*)", line (\d+), in (.+?)\s*$')
TASK_MARKER_RE = re.compile(r"^\s*<task>")
CARET_RE = re.compile(r"^[\s^~]+$")

FORMAT_VERSION = 1


class HangFormatError(Exception):
    """Raised when a hang dump file cannot be read or formatted."""


def _new_thread(pid, thread_id, inner):
    """Build a thread entry from the header's parenthesized state text."""
    state_text = (inner or "").split(";")[0]
    tags = [t.strip() for t in state_text.split(",") if t.strip()]
    return {
        "pid": int(pid),
        "thread_id": int(thread_id),
        "state": tags,
        "is_main_thread": "main thread" in tags,
        "has_gil": "has GIL" in tags,
        "on_cpu": "on CPU" in tags,
        "waiting_for_gil": "waiting for GIL" in tags,
        "has_exception": "has exception" in tags,
        "idle": "idle" in tags,
        "task_markers": 0,
        "frames": [],
        "current": None,
    }


def parse_dump(text, include_source=False):
    """Parse Tachyon dump text. Returns {"threads": [...], "unparsed_lines": n}.

    Frames are listed oldest first (most recent call last), so the last frame
    is where the thread is right now. Source lines are dropped by default so
    no code or data text is stored (NFR-05).
    """
    threads = []
    current = None
    task_index = 0
    last_frame = None
    unparsed = 0

    for raw in (text or "").splitlines():
        if not raw.strip():
            continue
        header = HEADER_RE.match(raw)
        if header:
            current = _new_thread(*header.groups())
            threads.append(current)
            task_index = 0
            last_frame = None
            continue
        if current is None:
            continue  # text before the first header
        if TASK_MARKER_RE.match(raw):
            task_index += 1
            current["task_markers"] += 1
            continue
        frame_match = FRAME_RE.match(raw)
        if frame_match:
            file_name, line_no, func = frame_match.groups()
            last_frame = {
                "file": file_name,
                "line": int(line_no),
                "function": func,
                "task_index": task_index,
            }
            current["frames"].append(last_frame)
            continue
        if CARET_RE.match(raw):
            continue  # highlight markers under a source line
        if raw[0] in " \t" and last_frame is not None:
            if include_source:
                last_frame["source"] = raw.strip()
            continue
        unparsed += 1

    for thread in threads:
        if thread["frames"]:
            thread["current"] = dict(thread["frames"][-1])
    return {"threads": threads, "unparsed_lines": unparsed}


def summarize(threads):
    """Quick facts for triage: who holds the GIL, who is idle, where each is stuck."""
    return {
        "thread_count": len(threads),
        "threads_with_gil": sum(t["has_gil"] for t in threads),
        "threads_waiting_for_gil": sum(t["waiting_for_gil"] for t in threads),
        "idle_threads": sum(t["idle"] for t in threads),
        "threads_with_exception": sum(t["has_exception"] for t in threads),
        "task_markers": sum(t["task_markers"] for t in threads),
        "stuck_at": [
            {
                "thread_id": t["thread_id"],
                "function": t["current"]["function"],
                "file": t["current"]["file"],
                "line": t["current"]["line"],
            }
            for t in threads if t["current"]
        ],
    }


def format_record(record, include_source=False):
    """Hang dump record (from hang_dumper) -> structured record."""
    parsed = parse_dump(record.get("dump", ""), include_source)
    out = {key: record.get(key) for key in (
        "pid", "url", "timestamp", "failures",
        "all_threads", "async_aware", "warnings")}
    out["type"] = "hang_dump_structured"
    out["format_version"] = FORMAT_VERSION
    out["threads"] = parsed["threads"]
    out["unparsed_lines"] = parsed["unparsed_lines"]
    out["summary"] = summarize(parsed["threads"])
    return out


def format_file(path, out_path=None, include_source=False):
    """Read a hang_*.json file and write hang_*_structured.json next to it.

    The original raw file is never modified, so the evidence stays intact.
    """
    try:
        with open(path, encoding="utf-8") as fh:
            record = json.load(fh)
    except OSError as exc:
        raise HangFormatError(f"Cannot read {path}: {exc}") from exc
    except json.JSONDecodeError as exc:
        raise HangFormatError(f"{path} is not valid JSON: {exc}") from exc
    if not isinstance(record, dict) or record.get("type") != "hang_dump":
        raise HangFormatError(f"{path} is not a hang_dump record")

    structured = format_record(record, include_source)
    if out_path is None:
        root, ext = os.path.splitext(path)
        out_path = f"{root}_structured{ext or '.json'}"
    tmp = out_path + ".tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(structured, fh, indent=2)
        os.replace(tmp, out_path)
    except OSError as exc:
        raise HangFormatError(f"Cannot save {out_path}: {exc}") from exc
    return out_path


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="tachyonpulse-hang-format",
        description="Convert a raw hang dump file into structured JSON.",
    )
    parser.add_argument("path", help="hang_<pid>_<time>.json from hang_dumper")
    parser.add_argument("--include-source", action="store_true",
                        help="Keep source code lines (off by default for privacy)")
    args = parser.parse_args(argv)
    try:
        print(format_file(args.path, include_source=args.include_source))
    except HangFormatError as exc:
        raise SystemExit(f"Error: {exc}")


if __name__ == "__main__":
    main()