import json
import tempfile
import threading
import unittest
import urllib.request
from pathlib import Path
from unittest.mock import patch

from kgverify.__main__ import batch
from kgverify.engine import Verifier
from kgverify.io import rows
from kgverify.server import make_server


class IntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine = Verifier("examples/corpus.jsonl", "examples/findings.jsonl")
        cls.samples = list(rows("examples/claims.jsonl"))

    def test_examples_and_provenance(self):
        labels = ["SUPPORT", "CONTRADICT", "NOINFO", "SUPPORT", "SUPPORT"]
        for sample, label in zip(self.samples, labels):
            with self.subTest(sample=sample):
                result = self.engine.verify(sample["claim"], sample["id"])
                self.assertEqual(result["label"], label, result["reason"])
                self.assertEqual(bool(result["evidence"]), label != "NOINFO")
                for e in result["evidence"]:
                    doc = self.engine.docs[e["doc_id"]]
                    self.assertEqual(doc["abstract"][e["sent_id"]], e["text"])

    def test_ignore_annotations_and_atomic_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            src, out = Path(tmp) / "in", Path(tmp) / "out"
            sample = self.samples[0]
            decorated = dict(sample, evidence={"123": "false"}, cited_doc_ids=[123],
                             label="CONTRADICT")
            src.write_text(json.dumps(decorated))
            batch(self.engine, src, out)
            self.assertEqual(list(rows(out)), [self.engine.verify(sample["claim"], sample["id"])])
            with self.assertRaises(ValueError):
                batch(self.engine, src, out)
            out.unlink()
            src.write_text((json.dumps(sample) + "\n") * 2)
            with self.assertRaises(ValueError):
                batch(self.engine, src, out)
            self.assertFalse(out.exists())

    @patch("kgverify.llm.review", side_effect=ValueError("invalid"))
    def test_fallback(self, review):
        engine = Verifier("examples/corpus.jsonl", "examples/findings.jsonl", model="mock")
        result = engine.verify(self.samples[0]["claim"])
        review.assert_called_once()
        self.assertTrue(result["warning"])
        self.assertEqual(result["method"], "rules")
        self.assertEqual(result["label"], result["rules"]["label"])

    def test_http(self):
        with make_server(self.engine, 0) as server:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                base = f"http://127.0.0.1:{server.server_port}"
                with urllib.request.urlopen(base + "/api/info") as resp:
                    self.assertEqual(json.load(resp), self.engine.stats)
                req = urllib.request.Request(
                    base + "/api/verify", json.dumps(self.samples[0]).encode(),
                    {"Content-Type": "application/json"})
                with urllib.request.urlopen(req) as resp:
                    self.assertEqual(json.load(resp)["id"], 1)
            finally:
                server.shutdown()
                thread.join()
