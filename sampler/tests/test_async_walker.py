"""Async walker tests (no Python 3.15 or live process needed)."""
import unittest

from sampler import async_walker as aw
from sampler import hang_formatter as hf


def frame(file, func, line=1, task=0):
    return {"file": file, "function": func, "line": line, "task_index": task}


def thread(tid, frames, idle=False):
    return {"thread_id": tid, "idle": idle, "has_gil": False, "frames": frames}


class TestCleanFrames(unittest.TestCase):
    def test_drops_broken_frames(self):
        frames = [
            frame("a.py", "f"),
            {"file": "", "function": "g", "line": 2},
            {"file": "b.py", "function": "h", "line": 0},
            {"file": "c.py", "function": "", "line": 3},
            {"file": "d.py", "function": "x", "line": None},
        ]
        kept, dropped = aw.clean_frames(frames)
        self.assertEqual(len(kept), 1)
        self.assertEqual(dropped, 4)


class TestCollapse(unittest.TestCase):
    def test_collapses_long_runs(self):
        frames = [frame("a.py", "rec")] * 5 + [frame("a.py", "leaf", 9)]
        out = aw.collapse_recursion(frames)
        self.assertEqual(len(out), 2)
        self.assertEqual(out[0]["repeat"], 5)
        self.assertNotIn("repeat", out[1])

    def test_short_runs_are_kept(self):
        frames = [frame("a.py", "f")] * 2
        self.assertEqual(len(aw.collapse_recursion(frames)), 2)

    def test_different_tasks_not_merged(self):
        frames = [frame("a.py", "f", task=0)] * 2 + [frame("a.py", "f", task=1)] * 2
        self.assertEqual(len(aw.collapse_recursion(frames, min_repeat=3)), 4)

    def test_invalid_min_repeat(self):
        with self.assertRaises(ValueError):
            aw.collapse_recursion([], min_repeat=1)


class TestTruncate(unittest.TestCase):
    def test_keeps_oldest_and_newest(self):
        frames = [frame("a.py", f"f{i}", i + 1) for i in range(10)]
        out, omitted = aw.truncate_frames(frames, max_depth=4)
        self.assertEqual([f["function"] for f in out], ["f0", "f1", "f8", "f9"])
        self.assertEqual(omitted, 6)

    def test_short_stack_unchanged(self):
        frames = [frame("a.py", "f")]
        out, omitted = aw.truncate_frames(frames, max_depth=4)
        self.assertEqual((len(out), omitted), (1, 0))

    def test_invalid_depth(self):
        with self.assertRaises(ValueError):
            aw.truncate_frames([], max_depth=1)


class TestChains(unittest.TestCase):
    def test_split_by_task_index(self):
        frames = [frame("a.py", "outer"), frame("a.py", "mid"),
                  frame("b.py", "inner", task=1)]
        chains = aw.split_task_chains(frames)
        self.assertEqual(len(chains), 2)
        self.assertEqual(chains[0]["await_chain"], "outer -> mid")
        self.assertEqual(chains[1]["current"]["function"], "inner")


class TestWalk(unittest.TestCase):
    def test_empty_thread_is_marked_torn(self):
        view = aw.walk_thread(thread(1, []))
        self.assertTrue(view["possibly_torn"])
        self.assertIsNone(view["current"])
        self.assertEqual(view["chains"], [])

    def test_deep_recursion_collapses_not_truncates(self):
        view = aw.walk_thread(thread(1, [frame("a.py", "rec")] * 1000))
        self.assertEqual(view["current"]["repeat"], 1000)
        self.assertEqual(view["omitted_frames"], 0)

    def test_very_deep_stack_is_truncated_but_keeps_current(self):
        frames = [frame("a.py", f"f{i}", i + 1) for i in range(500)]
        view = aw.walk_thread(thread(1, frames), max_depth=50)
        self.assertEqual(view["omitted_frames"], 450)
        self.assertEqual(view["current"]["function"], "f499")

    def test_blocker_candidates(self):
        blocked = thread(1, [frame("asyncio/base_events.py", "run_forever"),
                             frame("app.py", "handler", 7)])
        parked = thread(2, [frame("asyncio/base_events.py", "run_forever"),
                            frame("selectors.py", "select")], idle=True)
        worker = thread(3, [frame("threading.py", "wait")], idle=True)
        result = aw.walk_threads([blocked, parked, worker])
        summary = result["summary"]
        self.assertEqual(summary["threads_walked"], 3)
        self.assertEqual(summary["chains_total"], 3)
        self.assertEqual(summary["possibly_torn_threads"], 0)
        self.assertEqual(len(summary["blocker_candidates"]), 1)
        self.assertEqual(summary["blocker_candidates"][0]["function"], "handler")
        self.assertEqual(summary["blocker_candidates"][0]["thread_id"], 1)

    def test_hang_formatter_includes_async_view(self):
        text = (
            "Stack dump for PID 9, thread 1 (main thread, has GIL, on CPU; most recent call last):\n"
            '  File "/usr/lib/python3.15/asyncio/base_events.py", line 100, in run_forever\n'
            '  File "app.py", line 7, in handler\n'
        )
        out = hf.format_record({"pid": 9, "dump": text})
        candidates = out["async_view"]["summary"]["blocker_candidates"]
        self.assertEqual(candidates[0]["function"], "handler")


if __name__ == "__main__":
    unittest.main()