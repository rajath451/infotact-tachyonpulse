"""Streamer tests (no Python 3.15 or live process needed)."""
import io
import json
import unittest

from sampler import streamer as st


def fake_ok(lines):
    return lambda pid, **kw: {"status": "ok", "lines": lines, "error": None, "attempts": 1}


class BrokenOut:
    def write(self, text):
        raise BrokenPipeError

    def flush(self):
        pass


class TestStreamer(unittest.TestCase):
    def test_emits_requested_windows(self):
        out = io.StringIO()
        r = st.stream_windows(7, out, max_windows=2, sample_fn=fake_ok(["a;b 3", "c 1"]))
        self.assertEqual(r["status"], "ok")
        self.assertEqual(r["windows"], 2)
        types = [json.loads(l)["type"] for l in out.getvalue().splitlines()]
        self.assertEqual(types, ["batch", "window_end", "batch", "window_end"])

    def test_window_numbers_increase(self):
        out = io.StringIO()
        st.stream_windows(7, out, max_windows=3, sample_fn=fake_ok(["a 1"]))
        ends = [json.loads(l) for l in out.getvalue().splitlines()
                if json.loads(l)["type"] == "window_end"]
        self.assertEqual([e["window"] for e in ends], [0, 1, 2])

    def test_empty_window_still_marks_end(self):
        out = io.StringIO()
        st.stream_windows(7, out, max_windows=1, sample_fn=fake_ok([]))
        lines = out.getvalue().splitlines()
        self.assertEqual(len(lines), 1)
        self.assertEqual(json.loads(lines[0])["stacks"], 0)

    def test_stops_when_target_exits(self):
        def dead(pid, **kw):
            return {"status": "target_exited", "lines": [], "error": "gone", "attempts": 1}
        r = st.stream_windows(7, io.StringIO(), max_windows=5, sample_fn=dead)
        self.assertEqual(r["status"], "target_exited")
        self.assertEqual(r["windows"], 0)

    def test_reader_closed_does_not_crash(self):
        r = st.stream_windows(7, BrokenOut(), max_windows=2, sample_fn=fake_ok(["a 1"]))
        self.assertEqual(r["status"], st.STATUS_READER_CLOSED)

    def test_ctrl_c_stops_cleanly(self):
        def interrupt(pid, **kw):
            raise KeyboardInterrupt
        r = st.stream_windows(7, io.StringIO(), sample_fn=interrupt)
        self.assertEqual(r["status"], st.STATUS_STOPPED)


if __name__ == "__main__":
    unittest.main()