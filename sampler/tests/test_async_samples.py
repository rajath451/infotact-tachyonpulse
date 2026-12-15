"""Tests using realistic async + thread folded-stack samples."""
import json
import time
import unittest

from sampler import formatter as fmt

# Sample lines in the "frame_a;frame_b count" format.
# NOTE: real --async-aware output may differ; update after checking on Python 3.15.
SAMPLE_LINES = [
    "main;serve;uvicorn.run;asyncio.run;<task>;handle_request;block_route;time.sleep 50",
    "main;serve;uvicorn.run;asyncio.run;<task>;handle_request;health_check 12",
    "main;serve;uvicorn.run;asyncio.run;<task>;handle_request;block_route;time.sleep 25",
    "worker_thread;run_job;compute_hash 30",
    "worker_thread;run_job;write_file 8",
    "worker_thread;run_job;compute_hash 10",
    "",
    "garbage line without count",
    "main;broken 0",
]


class TestAsyncSamples(unittest.TestCase):
    def setUp(self):
        self.records = fmt.to_records(SAMPLE_LINES)

    def test_bad_lines_are_skipped(self):
        stacks = [r[fmt.KEY_STACK] for r in self.records]
        self.assertNotIn("main;broken", stacks)
        self.assertEqual(len(self.records), 4)  # 2 merged tasks + 2 merged threads

    def test_duplicate_stacks_merge(self):
        by_stack = {r[fmt.KEY_STACK]: r[fmt.KEY_COUNT] for r in self.records}
        self.assertEqual(
            by_stack["worker_thread;run_job;compute_hash"], 40
        )
        self.assertEqual(
            by_stack[
                "main;serve;uvicorn.run;asyncio.run;<task>;handle_request;block_route;time.sleep"
            ],
            75,
        )

    def test_split_by_kind(self):
        threads, tasks = fmt.split_by_kind(self.records)
        self.assertEqual(len(threads), 2)
        self.assertEqual(len(tasks), 2)

    def test_summary_totals(self):
        summary = fmt.summarize(self.records)
        self.assertEqual(summary["thread_samples"], 48)
        self.assertEqual(summary["task_samples"], 87)

    def test_busiest_stack_first(self):
        counts = [r[fmt.KEY_COUNT] for r in self.records]
        self.assertEqual(counts, sorted(counts, reverse=True))

    def test_payload_is_json_serializable(self):
        payload = fmt.build_payload(4321, "wall", 1000, SAMPLE_LINES)
        text = json.dumps(payload)
        self.assertEqual(json.loads(text)[fmt.KEY_PID], 4321)

    def test_folded_text_roundtrip(self):
        text = fmt.to_folded_text(self.records)
        again = fmt.to_records(text.splitlines())
        self.assertEqual(again, self.records)

    def test_frames_with_spaces(self):
        line = 'main;File "app.py", line 3 in handler 5'
        stack, count = fmt.parse_folded_line(line)
        self.assertEqual(count, 5)
        self.assertEqual(stack, 'main;File "app.py", line 3 in handler')

    def test_large_input_is_fast(self):
        lines = [f"a;b;func_{i % 500} 1" for i in range(100_000)]
        start = time.perf_counter()
        records = fmt.to_records(lines)
        elapsed = time.perf_counter() - start
        self.assertEqual(len(records), 500)
        self.assertLess(elapsed, 5.0)


if __name__ == "__main__":
    unittest.main()