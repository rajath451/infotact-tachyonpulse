"""Serializer tests (no Python 3.15 needed)."""
import io
import json
import unittest

from sampler import formatter as fmt
from sampler import serializer as ser

LINES = ["a;b;c 12", "a;d 5", "x;y 3"]


class TestSerializer(unittest.TestCase):
    def setUp(self):
        self.records = fmt.to_records(LINES)

    def test_sanitize_semicolon_and_newline(self):
        self.assertEqual(ser.sanitize_frame("f;g\nh"), "f:g h")

    def test_stack_to_line(self):
        self.assertEqual(ser.stack_to_line(["a", "b"], 7), "a;b 7")

    def test_folded_roundtrip(self):
        text = ser.encode_folded(self.records)
        self.assertEqual(fmt.to_records(text.splitlines()), self.records)

    def test_batches_split_by_size(self):
        batches = list(ser.encode_batches(self.records, pid=9, batch_size=2))
        self.assertEqual(len(batches), 2)
        first = json.loads(batches[0])
        self.assertEqual(first["seq"], 0)
        self.assertEqual(first["pid"], 9)
        self.assertEqual(len(first["samples"]), 2)

    def test_invalid_batch_size(self):
        with self.assertRaises(ValueError):
            list(ser.encode_batches(self.records, batch_size=0))

    def test_stream_roundtrip(self):
        buf = io.StringIO()
        count = ser.write_stream(self.records, buf, pid=1, batch_size=2)
        self.assertEqual(count, 2)
        pairs = ser.decode_stream(buf.getvalue().splitlines())
        self.assertEqual(sorted(pairs), sorted((r[fmt.KEY_STACK], r[fmt.KEY_COUNT]) for r in self.records))

    def test_decode_rejects_bad_line(self):
        with self.assertRaises(ValueError):
            ser.decode_batch('{"type": "other"}')

    def test_decode_stream_handles_stream_end(self):
        batches = list(ser.encode_batches(self.records, pid=1, batch_size=2))
        batches.append('{"type": "stream_end", "seq": 2}')
        pairs = ser.decode_stream(batches)
        self.assertEqual(sorted(pairs), sorted((r[fmt.KEY_STACK], r[fmt.KEY_COUNT]) for r in self.records))

    def test_empty_records(self):
        self.assertEqual(list(ser.encode_batches([])), [])


if __name__ == "__main__":
    unittest.main()
