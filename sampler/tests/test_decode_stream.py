"""Regression tests for decode_stream at stream end."""
import io
import unittest

from sampler import serializer as ser
from sampler import streamer as st


class TestDecodeStream(unittest.TestCase):
    def test_skips_window_end_markers(self):
        lines = [
            '{"type":"batch","seq":0,"pid":1,"samples":[["a;b",3]]}',
            '{"type":"window_end","window":0,"pid":1,"stacks":1}',
        ]
        self.assertEqual(ser.decode_stream(lines), [("a;b", 3)])

    def test_truncated_last_line_does_not_crash(self):
        lines = [
            '{"type":"batch","seq":0,"pid":1,"samples":[["a",1]]}',
            '{"type":"batch","seq":1,"pid":1,"samples":[["b",',
        ]
        self.assertEqual(ser.decode_stream(lines), [("a", 1)])

    def test_strict_mode_still_raises(self):
        with self.assertRaises(ValueError):
            ser.decode_stream(['{"type":"batch","samples":['], strict=True)

    def test_blank_and_non_object_lines(self):
        self.assertEqual(ser.decode_stream(["", "   ", "[1,2]", "42"]), [])

    def test_bad_sample_entry_skipped(self):
        line = '{"type":"batch","samples":[["a",1],["bad"],["c",2]]}'
        self.assertEqual(ser.decode_stream([line]), [("a", 1), ("c", 2)])

    def test_roundtrip_with_real_streamer_output(self):
        out = io.StringIO()
        fake = lambda pid, **kw: {"status": "ok", "lines": ["a;b 3", "c 1"],
                                  "error": None, "attempts": 1}
        st.stream_windows(7, out, max_windows=2, sample_fn=fake)
        pairs = ser.decode_stream(out.getvalue().splitlines())
        self.assertEqual(sorted(pairs), [("a;b", 3), ("a;b", 3), ("c", 1), ("c", 1)])

    def test_cut_stream_from_streamer(self):
        out = io.StringIO()
        fake = lambda pid, **kw: {"status": "ok", "lines": ["a 2"],
                                  "error": None, "attempts": 1}
        st.stream_windows(7, out, max_windows=1, sample_fn=fake)
        cut = out.getvalue()[:-15]  # chop the end of the last line
        ser.decode_stream(cut.splitlines())  # must not raise


if __name__ == "__main__":
    unittest.main()