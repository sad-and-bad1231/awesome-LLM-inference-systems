import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import check_stream as stream


class StreamTest(unittest.TestCase):
    def setUp(self):
        self.case = next(stream.inputs(1, 3))
        self.plan = {0: self.case}

    def capture(self, mutate=None, tail=(b"data: [DONE]",)):
        with patch.object(stream.http.client, "HTTPConnection") as mock:
            conn = mock.return_value
            response = conn.getresponse.return_value.__enter__.return_value
            response.status = 200

            def events():
                body = json.loads(conn.request.call_args.args[2])
                self.assertTrue(body["return_token_ids"])
                self.assertEqual(body["stream_options"], {"include_usage": True})
                self.assertFalse(body["add_special_tokens"])
                rid = "cmpl-" + body["request_id"]
                frames = [
                    {"id": rid, "choices": [{"index": 0, "prompt_token_ids": body["prompt"],
                                             "token_ids": [2, 2]}]},
                    {"id": rid, "choices": [{"index": 0, "token_ids": [3],
                                             "finish_reason": "length"}]},
                    {"id": rid, "choices": [], "usage": {
                        "prompt_tokens": 3, "completion_tokens": 3, "total_tokens": 6}},
                ]
                if mutate:
                    mutate(frames)
                yield b": keep-alive\r\n"
                for frame in frames:
                    yield b"data: " + json.dumps(frame).encode() + b"\r\n"
                    yield b"\r\n"
                yield from tail

            response.__iter__.side_effect = events
            row = stream.capture(self.case, 8000, "test", 3)
            conn.close.assert_called_once()
            return row

    def test_same_token_may_repeat_across_deltas(self):
        row = self.capture()
        self.assertEqual(row["response_id"], "cmpl-" + row["request_id"])
        self.assertEqual(row["prompt_echo"], "matched")
        self.assertEqual(stream.token_ids(row), [2, 2, 3])
        self.assertEqual(row["chunks"], [[2, 2], [3]])
        other = self.capture()
        other["chunks"] = [[2], [2, 3]]
        self.assertEqual(list(stream.compare(self.plan, {0: row}, {0: other}, 3)), [])

    def test_response_id_is_checked_on_every_frame(self):
        for i in range(3):
            with self.subTest(frame=i):
                wrong = self.capture(lambda frames: frames[i].update(id="cmpl-other"))
                self.assertIn("响应 ID", wrong["error"])
                self.assertEqual(wrong["response_id"], "cmpl-other")
                missing = self.capture(lambda frames: frames[i].pop("id"))
                self.assertIn("响应 ID", missing["error"])

        def replay(frames):
            for frame in frames:
                frame["id"] = "cmpl-stale"

        self.assertIn("响应 ID", self.capture(replay)["error"])

    def test_prompt_echo_missing_and_mismatched_are_distinct(self):
        missing = self.capture(lambda frames: frames[0]["choices"][0].pop("prompt_token_ids"))
        wrong = self.capture(lambda frames: frames[0]["choices"][0].update(prompt_token_ids=[9] * 3))
        self.assertEqual(missing["prompt_echo"], "missing")
        self.assertIn("无法核验", missing["error"])
        self.assertEqual(wrong["prompt_echo"], "mismatch")
        self.assertIn("输入 ID 不符", wrong["error"])

    def test_terminal_and_error(self):
        done = b"data: [DONE]"
        for tail in ([], [done, done], [done, b"data: {}"], [b'data: {"error": "test"}', done]):
            with self.subTest(tail=tail):
                row = self.capture(tail=tail)
                self.assertTrue(row["error"])
                self.assertEqual(len(row["chunks"]), 2)
        error = self.capture(lambda frames: frames.insert(0, {"error": {"message": "failed"}}))
        self.assertEqual(error["error"], "SSE error")

    def test_only_one_trailing_usage_after_finish(self):
        for change in (
            lambda f: f.pop(),
            lambda f: f.insert(0, f.pop()),
            lambda f: f.insert(1, f.pop()),
            lambda f: f.append(f[-1]),
            lambda f: f.insert(-1, dict(f[-1], usage={"total_tokens": 0})),
            lambda f: f[-1].update(choices=f[1]["choices"]),
            lambda f: f.insert(-1, f[0]),
            lambda f: f.append(f[0]),
        ):
            with self.subTest(change=change):
                self.assertTrue(self.capture(change)["error"])

    def test_malformed_frames_are_recorded_as_errors(self):
        for invalid in (None, [], "bad", 7, True):
            with self.subTest(value=invalid):
                self.assertTrue(self.capture(lambda f: f.insert(1, invalid))["error"])
                self.assertTrue(self.capture(lambda f: f[-1].update(usage=invalid))["error"])
                self.assertTrue(self.capture(lambda f: f[0].update(choices=[invalid]))["error"])
        for tail in ([b"data: {"], [b"data: {}data: [DONE]"], [b"not a data event"]):
            self.assertTrue(self.capture(tail=tail)["error"])

    def test_stop_and_counts(self):
        for field in ("prompt_tokens", "completion_tokens", "total_tokens"):
            for bad in (0, 3.0, False):
                with self.subTest(field=field, bad=bad):
                    self.assertTrue(self.capture(lambda f: f[-1]["usage"].update({field: bad}))["error"])
        for finish in (None, "stop"):
            self.assertTrue(self.capture(lambda f: f[1]["choices"][0].update(finish_reason=finish))["error"])

    def test_invalid_choice_or_output_ids(self):
        for fields in ({"index": 1}, {"index": False}, {"token_ids": [-1]}, {"token_ids": [True]},
                       {"token_ids": None}, {"token_ids": [2]}, {"token_ids": "23"}):
            with self.subTest(fields=fields):
                self.assertTrue(self.capture(lambda f: f[0]["choices"][0].update(fields))["error"])

    def test_pair_by_case_and_find_first_difference(self):
        a = self.capture()
        b = self.capture()
        b["chunks"] = [[2, 4, 5]]
        diff = list(stream.compare(self.plan, {0: a}, {0: b}, 3))
        self.assertIn("1，2 / 4", diff[0][1])
        with self.assertRaises(ValueError):
            list(stream.compare(self.plan, {0: a}, {}, 3))
        with self.assertRaisesRegex(ValueError, "重复请求 ID"):
            list(stream.compare({0: self.case, 1: self.case}, {0: a, 1: a}, {0: b, 1: b}, 3))

    def test_reused_capture_or_overlapping_arms(self):
        a, b, c = self.capture(), self.capture(), self.capture()
        with self.assertRaisesRegex(ValueError, "重复请求 ID"):
            list(stream.compare(self.plan, {0: a}, {0: a}, 3))
        with self.assertRaisesRegex(ValueError, "重复请求 ID"):
            list(stream.compare({0: self.case, 1: self.case}, {0: a, 1: b}, {0: c, 1: a}, 3))
        b["response_id"] = a["response_id"]
        self.assertIn("响应 ID", list(stream.compare(self.plan, {0: a}, {0: b}, 3))[0][1])

    def test_reject_duplicate_cases(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "fixture.jsonl"
            path.write_text((json.dumps(self.case) + "\n") * 2)
            with self.assertRaises(ValueError):
                stream.read_rows(path)
