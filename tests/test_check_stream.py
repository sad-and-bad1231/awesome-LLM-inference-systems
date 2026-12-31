import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import check_stream as stream


class StreamTest(unittest.TestCase):
    def setUp(self):
        self.case = next(stream.inputs(1, 3))
        self.events = [
            {"choices": [{"index": 0, "token_ids": [2, 2]}]},
            {"choices": [{"index": 0, "token_ids": [3], "finish_reason": "length"}]},
            {"choices": [], "usage": {"prompt_tokens": 3, "completion_tokens": 3, "total_tokens": 6}},
        ]

    def capture(self, tail=(b"data: [DONE]",)):
        with patch.object(stream.http.client, "HTTPConnection") as mock:
            response = mock.return_value.getresponse.return_value.__enter__.return_value
            response.status = 200
            response.__iter__.return_value = [
                *(b"data: " + json.dumps(e).encode() for e in self.events), *tail]
            row = stream.capture(self.case, 8000, "test", 3)
            payload = json.loads(mock.return_value.request.call_args.args[2])
            self.assertTrue(payload["return_token_ids"])
            return row

    def test_same_token_may_repeat_across_deltas(self):
        row = self.capture()
        self.assertEqual(stream.token_ids(row), [2, 2, 3])
        self.assertEqual(row["chunks"], [[2, 2], [3]])

    def test_terminal_and_error(self):
        for tail in ([], [b"data: [DONE]"] * 2, [b'data: {"error": "test"}', b"data: [DONE]"]):
            row = self.capture(tail)
            self.assertTrue(row["error"])
            self.assertEqual(len(row["chunks"]), 2)

    def test_stop_and_counts(self):
        for field in ("prompt_tokens", "completion_tokens", "total_tokens"):
            with patch.dict(self.events[-1]["usage"], {field: 0}):
                self.assertTrue(self.capture()["error"])
        self.events[1]["choices"][0]["finish_reason"] = "stop"
        self.assertTrue(self.capture()["error"])

    def test_pair_by_case_and_find_first_difference(self):
        a = self.capture()
        b = self.capture()
        b["chunks"] = [[2, 4, 5]]
        diff = list(stream.compare({0: self.case}, {0: a}, {0: b}, 3))
        self.assertIn("1，2 / 4", diff[0][1])
        with self.assertRaises(ValueError):
            list(stream.compare({0: self.case}, {0: a}, {}, 3))
        with self.assertRaises(ValueError):
            list(stream.compare({0: self.case, 1: self.case}, {0: a, 1: a}, {0: b, 1: b}, 3))

    def test_reject_duplicate_cases(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "fixture.jsonl"
            path.write_text((json.dumps(self.case) + "\n") * 2)
            with self.assertRaises(ValueError):
                stream.read_rows(path)
