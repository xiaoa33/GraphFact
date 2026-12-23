import io
import json
import os
import tempfile
import unittest
from http.client import IncompleteRead
from pathlib import Path
from unittest.mock import patch
from urllib.error import URLError

from kgverify.io import load
from kgverify.llm import parse_claim, review


class ContractTests(unittest.TestCase):
    def setUp(self):
        self.corpus = "examples/corpus.jsonl"
        self.docs, self.graph = load(self.corpus, "examples/findings.jsonl")

    def test_reject_invalid_findings(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "findings.jsonl"
            for change in ({"sent_id": -1}, {"doc_id": True}, {"text": "invented"},
                           {"numbers": "42"}, {"relation": "unknown"}, {"id": ""}):
                with self.subTest(change=change):
                    path.write_text(json.dumps({**self.graph[0], **change}))
                    with self.assertRaises(ValueError):
                        load(self.corpus, path)


def completion(obj=None, *, content=None, finish=None):
    choice = {"message": {"content": content if content is not None else json.dumps(obj)}}
    if finish is not None:
        choice["finish_reason"] = finish
    return io.BytesIO(json.dumps({"choices": [choice]}).encode("utf-8"))


@patch.dict(os.environ, {"KG_BASE_URL": "http://127.0.0.1:11434/v1",
                        "KG_MODEL_TIMEOUT": "45", "KG_API_KEY": ""})
@patch("kgverify.llm.urllib.request.urlopen")
class LLMTests(unittest.TestCase):
    def test_reference_validation(self, request):
        candidate = {"text": "sample", "findings": []}
        for refs in ([0], [1], [True], [], [0, 0], [-1]):
            obj = {"label": "SUPPORT", "reason": "sample", "citations": refs}
            request.return_value = completion(obj)
            if refs == [0]:
                self.assertEqual(review("claim", [candidate], "mock"), obj)
            else:
                with self.assertRaises(ValueError):
                    review("claim", [candidate], "mock")

    def test_review_preserves_sentence_provenance(self, request):
        candidates = [
            {"doc_id": 10, "sent_id": 2, "text": "The change was 7 µV.", "findings": []},
            {"doc_id": 10, "sent_id": 0, "text": "We examined seedlings.", "findings": []},
        ]
        obj = {"label": "SUPPORT", "citations": [0, 1], "reason": "候选 0 报告变化，候选 1 说明研究对象。"}
        request.return_value = completion(obj, finish="stop")
        self.assertEqual(review("The voltage changed by 7 µV in seedlings.", candidates, "mock"), obj)
        payload = json.loads(request.call_args.args[0].data)
        self.assertEqual(json.loads(payload["messages"][1]["content"])["candidates"],
                         [dict(row, index=i) for i, row in enumerate(candidates)])

    def test_only_length_triggers_retry(self, request):
        obj = {"label": "NOINFO", "citations": [], "reason": "证据不足"}
        request.side_effect = [completion(content='{"label":', finish="length"), completion(obj)]
        self.assertEqual(review("claim", [], "mock"), obj)
        first, second = [json.loads(call.args[0].data) for call in request.call_args_list]
        self.assertGreater(second.pop("max_tokens"), first.pop("max_tokens"))
        self.assertEqual(first, second)

        request.reset_mock()
        request.side_effect = [completion(obj, finish="length"), completion(obj, finish="length")]
        with self.assertRaisesRegex(ValueError, "截断"):
            review("claim", [], "mock")
        self.assertEqual(request.call_count, 2)

        for kwargs in ({"content": '{"label":'}, {"finish": "content_filter"}):
            with self.subTest(kwargs=kwargs):
                request.reset_mock(side_effect=True)
                request.return_value = completion(obj, **kwargs)
                with self.assertRaises(ValueError):
                    review("claim", [], "mock")
                request.assert_called_once()

    def test_reject_invalid_unicode(self, request):
        with self.assertRaises(UnicodeError):
            review("claim\ud800", [], "mock")
        request.assert_not_called()
        for response in (
            completion({"label": "NOINFO", "citations": [], "reason": "\ud800"}),
            io.BytesIO(b"\xff"),
        ):
            request.return_value = response
            with self.assertRaises(ValueError):
                review("claim", [], "mock")

    def test_timeout_does_not_retry(self, request):
        for error in (TimeoutError(), URLError(TimeoutError())):
            with self.subTest(error=error), patch.dict(os.environ, {"KG_MODEL_TIMEOUT": "2.5"}):
                request.reset_mock()
                request.side_effect = error
                with self.assertRaisesRegex(TimeoutError, "超时"):
                    review("claim", [], "mock")
                request.assert_called_once()
                self.assertEqual(request.call_args.kwargs["timeout"], 2.5)
        request.reset_mock()
        for invalid in ("0", "-1", "nan", "inf", "bad"):
            with self.subTest(invalid=invalid), patch.dict(os.environ, {"KG_MODEL_TIMEOUT": invalid}):
                with self.assertRaisesRegex(ValueError, "KG_MODEL_TIMEOUT"):
                    review("claim", [], "mock")
        request.assert_not_called()

    def test_incomplete_http_response(self, request):
        request.side_effect = IncompleteRead(b'{"choices":')
        with self.assertRaisesRegex(ValueError, "HTTP"):
            review("claim", [], "mock")
        request.assert_called_once()

    def test_parse_claim_contract(self, request):
        claim = "A shorter photoperiod reduced shoot length by 3 cm in seedlings."
        obj = {"subject": "a shorter photoperiod", "relation": "decrease", "object": "shoot length",
               "conditions": ["in seedlings"], "numbers": ["3 cm"]}
        request.return_value = completion(obj, finish="stop")
        self.assertEqual(parse_claim(claim, "mock"), obj)
        payload = json.loads(request.call_args.args[0].data)
        self.assertEqual(json.loads(payload["messages"][1]["content"]), {"claim": claim})

        for invalid in ({"subject": None}, {"relation": []}, {"conditions": "seedlings"},
                        {"numbers": [3]}, {"numbers": ["\ud800"]}, {"label": "SUPPORT"}):
            with self.subTest(invalid=invalid):
                request.return_value = completion({**obj, **invalid})
                with self.assertRaises(ValueError):
                    parse_claim(claim, "mock")
        request.return_value = completion({k: v for k, v in obj.items() if k != "object"})
        with self.assertRaises(ValueError):
            parse_claim(claim, "mock")
