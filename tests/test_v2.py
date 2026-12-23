import importlib.util
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from kgverify.engine import Verifier
from kgverify.io import rows
from kgverify.__main__ import batch

ARGS = ("examples/corpus.jsonl", "examples/findings.jsonl")


class V2Tests(unittest.TestCase):
    def test_resume(self):
        v = Verifier(*ARGS)
        first, second = list(rows("examples/claims.jsonl"))[:2]
        with tempfile.TemporaryDirectory() as tmp:
            src, out = Path(tmp)/"input", Path(tmp)/"out"
            src.write_text(json.dumps(first) + "\n" + json.dumps(second))
            with patch.object(v, "verify", side_effect=[v.verify(first["claim"], first["id"]), KeyboardInterrupt]):
                with self.assertRaises(KeyboardInterrupt):
                    batch(v, src, out, resume=True)
            self.assertFalse(out.exists())
            with patch.object(v, "verify", wraps=v.verify) as mock:
                batch(v, src, out, resume=True)
                mock.assert_called_once_with(second["claim"], second["id"])
            self.assertEqual([r["id"] for r in rows(out)], [first["id"], second["id"]])

    def test_optional_parser(self):
        v = Verifier(*ARGS, model="mock", llm_parse=True)
        with patch("kgverify.llm.parse_claim", side_effect=TimeoutError), patch(
                "kgverify.llm.review", side_effect=TimeoutError):
            r = v.verify("LPS increases protein succinylation.")
        self.assertEqual(r["method"], "rules")
        self.assertTrue(r["warning"])
        self.assertEqual(r["label"], "SUPPORT")

    @unittest.skipUnless(importlib.util.find_spec("onnxruntime") and
                         Path("data/nli/model_qint8_arm64.onnx").exists(), "未安装语义模型")
    def test_semantic(self):
        from kgverify.semantic import compatible
        self.assertFalse(compatible("Exercise significantly reduced mortality.", "Exercise reduced mortality."))
        self.assertFalse(compatible("Exercise reduced mortality.", "Exercise reduced mortality (only in rats, HR 0.8)."))
        self.assertFalse(compatible("CD4+ cells", "CD4- cells"))
        v = Verifier(*ARGS, semantic=True)
        for row, label in zip(rows("examples/claims.jsonl"), ["SUPPORT","CONTRADICT","NOINFO","SUPPORT","SUPPORT"]):
            r = v.verify(row["claim"])
            self.assertEqual(r["label"], label)
            self.assertEqual(len(r["semantic"]["scores"]), len(r["candidates"]))
            for c in r["candidates"]:
                for s in c["context"]:
                    self.assertEqual(s["text"], v.docs[s["doc_id"]]["abstract"][s["sent_id"]])
            for p in r["semantic"]["scores"]:
                self.assertAlmostEqual(sum(p.values()), 1, places=5)
