"""Hang formatter tests (no Python 3.15 or live process needed)."""
import json
import os
import tempfile
import unittest

from sampler import hang_formatter as hf

SAMPLE = '''Stack dump for PID 12345, thread 140735 (main thread, has GIL, on CPU; most recent call last):
  File "server.py", line 28, in serve
    await handle_request(req)
  File "handler.py", line 91, in handle_request
    result = expensive_call(req)
         ^^^^^^^^^^^^^^^^^^^

Stack dump for PID 12345, thread 140736 (idle; most recent call last):
  File "worker.py", line 10, in run
    time.sleep(1)
'''


class TestParse(unittest.TestCase):
    def test_two_threads(self):
        parsed = hf.parse_dump(SAMPLE)
        self.assertEqual(len(parsed["threads"]), 2)
        self.assertEqual(parsed["unparsed_lines"], 0)

    def test_header_flags(self):
        main, other = hf.parse_dump(SAMPLE)["threads"]
        self.assertEqual(main["thread_id"], 140735)
        self.assertEqual(main["state"], ["main thread", "has GIL", "on CPU"])
        self.assertTrue(main["is_main_thread"])
        self.assertTrue(main["has_gil"])
        self.assertTrue(main["on_cpu"])
        self.assertFalse(main["idle"])
        self.assertTrue(other["idle"])
        self.assertFalse(other["is_main_thread"])

    def test_frames_and_current(self):
        main = hf.parse_dump(SAMPLE)["threads"][0]
        self.assertEqual([f["function"] for f in main["frames"]], ["serve", "handle_request"])
        self.assertEqual(main["frames"][0]["line"], 28)
        self.assertEqual(main["current"]["function"], "handle_request")
        self.assertEqual(main["current"]["file"], "handler.py")

    def test_source_dropped_by_default(self):
        frame = hf.parse_dump(SAMPLE)["threads"][0]["frames"][0]
        self.assertNotIn("source", frame)

    def test_source_kept_when_asked(self):
        frames = hf.parse_dump(SAMPLE, include_source=True)["threads"][0]["frames"]
        self.assertEqual(frames[0]["source"], "await handle_request(req)")
        self.assertEqual(frames[1]["source"], "result = expensive_call(req)")  # caret line ignored

    def test_task_markers_split_chains(self):
        text = (
            "Stack dump for PID 1, thread 5 (has GIL; most recent call last):\n"
            '  File "a.py", line 1, in outer\n'
            "<task>\n"
            '  File "b.py", line 2, in inner\n'
        )
        thread = hf.parse_dump(text)["threads"][0]
        self.assertEqual(thread["task_markers"], 1)
        self.assertEqual([f["task_index"] for f in thread["frames"]], [0, 1])

    def test_unknown_lines_counted_not_fatal(self):
        text = SAMPLE + "Task-1 awaiting something\n"
        self.assertEqual(hf.parse_dump(text)["unparsed_lines"], 1)

    def test_empty_and_garbage_input(self):
        for text in ("", None, "no dump here\njust text"):
            parsed = hf.parse_dump(text)
            self.assertEqual(parsed["threads"], [])


class TestSummary(unittest.TestCase):
    def test_summary(self):
        s = hf.summarize(hf.parse_dump(SAMPLE)["threads"])
        self.assertEqual(s["thread_count"], 2)
        self.assertEqual(s["threads_with_gil"], 1)
        self.assertEqual(s["idle_threads"], 1)
        self.assertEqual(s["stuck_at"][0]["function"], "handle_request")
        self.assertEqual(s["stuck_at"][1]["function"], "run")


class TestFiles(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = os.path.join(self.tmp.name, "hang_42_1000.json")
        record = {"type": "hang_dump", "pid": 42, "url": "http://x/health",
                  "timestamp": 1000.0, "failures": 2, "all_threads": True,
                  "async_aware": True, "warnings": [], "dump": SAMPLE}
        with open(self.path, "w", encoding="utf-8") as fh:
            json.dump(record, fh)

    def test_format_file_writes_structured_copy(self):
        out = hf.format_file(self.path)
        self.assertTrue(out.endswith("_structured.json"))
        with open(out, encoding="utf-8") as fh:
            data = json.load(fh)
        self.assertEqual(data["type"], "hang_dump_structured")
        self.assertEqual(data["pid"], 42)
        self.assertEqual(len(data["threads"]), 2)
        self.assertEqual(data["format_version"], 1)

    def test_original_file_untouched(self):
        hf.format_file(self.path)
        with open(self.path, encoding="utf-8") as fh:
            self.assertEqual(json.load(fh)["type"], "hang_dump")

    def test_wrong_type_rejected(self):
        bad = os.path.join(self.tmp.name, "other.json")
        with open(bad, "w", encoding="utf-8") as fh:
            json.dump({"type": "batch"}, fh)
        with self.assertRaises(hf.HangFormatError):
            hf.format_file(bad)

    def test_missing_and_invalid_files(self):
        with self.assertRaises(hf.HangFormatError):
            hf.format_file(os.path.join(self.tmp.name, "nope.json"))
        broken = os.path.join(self.tmp.name, "broken.json")
        with open(broken, "w", encoding="utf-8") as fh:
            fh.write("{not json")
        with self.assertRaises(hf.HangFormatError):
            hf.format_file(broken)


if __name__ == "__main__":
    unittest.main()