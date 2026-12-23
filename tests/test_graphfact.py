"""Unit and integration tests for Member A's GraphFact handoff adapter."""
import importlib.util
import json
import threading
import unittest
import urllib.request
from pathlib import Path
from unittest.mock import patch

from kgverify.graphfact import (
    GraphFactVerifier,
    inspect_finding_for_claim,
    map_finding_relation,
    validate_graphfact_answer,
)
from kgverify.reasoning import parse
from kgverify.server import make_server


def _sample_context(
    *,
    claim="Drug A increases marker B in human cells.",
    doc_id=1001,
    sent_id=2,
    text="Drug A increased marker B in human cells.",
    relation_category="EFFECT",
    direction="INCREASE",
    polarity="AFFIRMED",
    origin="CURRENT_RESULT",
    subj_combo="SINGLE",
    subj_text="Drug A",
    obj_text="marker B",
    species_text="human",
    setting="IN_VITRO",
    retrieval_role="seed",
    finding_link=True,
):
    skey = f"{doc_id}:{sent_id}"
    fid = f"{doc_id}/f1"
    return {
        "claim": claim,
        "papers": [{"doc_id": doc_id, "title": "Study of Drug A", "rank": 1}],
        "sentences": {
            skey: {
                "node_id": f"scifact_v1_test:S:{doc_id}:{sent_id}",
                "doc_id": doc_id,
                "sentence_id": sent_id,
                "text": text,
                "paper_path_verified": True,
                "finding_links": {fid: ["result_sentence_ids"]} if finding_link else {},
                "retrieval_role": retrieval_role,
                "channels": ["FINDING_EVIDENCE"] if finding_link else ["DIRECT_SENTENCE"],
            }
        },
        "findings": {
            fid: {
                "doc_id": doc_id,
                "statement": text,
                "relation_category": relation_category,
                "direction": direction,
                "polarity": polarity,
                "origin": origin,
                "evidence_basis": "EXPERIMENTAL",
                "subject": {"text": subj_text, "combination": subj_combo, "states": []},
                "object": {"text": obj_text, "combination": "SINGLE", "states": []},
                "condition_ref": "B1",
                "comparison_ref": "C1",
                "entity_ids": ["e1"],
                "transitions": [],
                "evidence_keys": [skey] if finding_link else [],
            }
        },
        "entities": {"e1": {"name": f"{species_text} cells", "type": "CELL", "taxon": "Mus musculus" if species_text == "mouse" else "Homo sapiens"}},
        "conditions": {
            "B1": {
                "doc_id": doc_id,
                "value": {
                    "biological_systems": [{"species_text": species_text, "entity_names": [species_text]}],
                    "setting": setting,
                },
            }
        },
        "comparisons": {"C1": {"doc_id": doc_id, "value": {}}},
    }


class _FakeGraphFactClient:
    def __init__(self, ctx, raw_finding=None, status="OK"):
        self.ctx = ctx
        self.raw_finding = raw_finding
        self.status = status
        self.validate_answer = validate_graphfact_answer

    def retrieve(self, claim):
        if self.status == "NO_CANDIDATES":
            return {
                "status": "NO_CANDIDATES",
                "context": {
                    "claim": claim, "papers": [], "sentences": {}, "findings": {},
                    "entities": {}, "conditions": {}, "comparisons": {},
                },
                "packing": {"characters": 0, "final_sentences": 0},
            }
        return {"status": "OK", "context": {**self.ctx, "claim": claim}, "packing": {"characters": 512}}

    def get_finding(self, doc_id, finding_id):
        if self.raw_finding is None:
            raise ValueError("not found")
        return {"doc_id": doc_id, "finding_id": finding_id, "finding": self.raw_finding, "local_entity_names": {}}

    def stats(self):
        return {
            "graphfact": True, "backend": "sqlite", "documents": 5183, "sentences": 45952,
            "findings": 48275, "entities": 58455, "sample_graph": False, "method_version": "v3-final",
        }


class GraphFactTests(unittest.TestCase):
    def test_validate_answer_two_citation_kinds_and_rejections(self):
        ctx = _sample_context()
        # Valid finding citation
        ans_finding = {
            "label": "SUPPORT",
            "explanation_zh": "发现支持命题。",
            "citations": [{"kind": "finding", "finding_id": "1001/f1", "doc_id": 1001, "sentence_ids": [2], "reason_zh": "原句直接支持。"}],
            "limitations_zh": ["仅限体外实验。"],
        }
        v = validate_graphfact_answer(ans_finding, ctx)
        self.assertEqual(v["status"], "PASSED")
        self.assertEqual(v["finding_citations"], 1)
        self.assertEqual(v["independent_sentence_citations"], 0)

        # Valid independent sentence citation (no finding_id)
        ans_sent = {
            "label": "SUPPORT",
            "explanation_zh": "原句支持命题。",
            "citations": [{"kind": "sentence", "doc_id": 1001, "sentence_ids": [2], "reason_zh": "原句直接支持。"}],
            "limitations_zh": [],
        }
        v2 = validate_graphfact_answer(ans_sent, ctx)
        self.assertEqual(v2["independent_sentence_citations"], 1)

        # Reject independent sentence citation claiming a finding_id
        bad_sent = dict(ans_sent, citations=[{"kind": "sentence", "finding_id": "1001/f1", "doc_id": 1001, "sentence_ids": [2], "reason_zh": "x"}])
        with self.assertRaises(ValueError):
            validate_graphfact_answer(bad_sent, ctx)

        # Reject fabricated EVIDENCED_BY edge
        ctx_unlinked = _sample_context(finding_link=False)
        with self.assertRaises(ValueError):
            validate_graphfact_answer(ans_finding, ctx_unlinked)

        # Reject decisive label with empty citations
        with self.assertRaises(ValueError):
            validate_graphfact_answer({**ans_finding, "citations": []}, ctx)

    def test_member_a_handoff_domain_guardrails(self):
        # 1. NEGATED + INCREASE is NEVER rewritten to DECREASE
        f_neg_inc = {"relation_category": "EFFECT", "direction": "INCREASE", "polarity": "NEGATED"}
        self.assertEqual(map_finding_relation(f_neg_inc), "not_increase")
        ctx_neg = _sample_context(
            claim="Drug A decreases marker B in human cells.",
            text="Drug A decreased marker B in human cells.",
            polarity="NEGATED",
            direction="INCREASE",
        )
        chk_neg = inspect_finding_for_claim(ctx_neg["claim"], parse(ctx_neg["claim"]), "1001/f1", ctx_neg["findings"]["1001/f1"], ctx_neg)
        self.assertIn("negated_increase_not_decrease", chk_neg["issues"])

        # 2. ALL_OF joint factors must NOT be split into single-factor claims
        ctx_joint = _sample_context(
            claim="Drug A increases marker B in human cells.",
            text="Drug A increased marker B in human cells.",
            subj_combo="ALL_OF",
            subj_text="Drug A combined with Drug C",
        )
        res_joint = GraphFactVerifier().verify_context(ctx_joint)
        self.assertEqual(res_joint["label"], "NOINFO")
        self.assertIn("all_of_joint_factor", res_joint["multi_dim_checks"][0]["issues"])
        self.assertEqual(res_joint["citation_validation"]["status"], "PASSED")

        # 3. ASSOCIATION does not automatically establish an intervention EFFECT
        ctx_assoc = _sample_context(
            claim="Drug A causes marker B in human cells.",
            text="Drug A caused marker B in human cells.",
            relation_category="ASSOCIATION",
        )
        chk_assoc = inspect_finding_for_claim(ctx_assoc["claim"], parse(ctx_assoc["claim"]), "1001/f1", ctx_assoc["findings"]["1001/f1"], ctx_assoc)
        self.assertIn("association_not_effect", chk_assoc["issues"])

        # 4. PRIOR_WORK / AUTHOR_INTERPRETATION distinguished from CURRENT_RESULT
        ctx_prior = _sample_context(origin="PRIOR_WORK")
        res_prior = GraphFactVerifier().verify_context(ctx_prior)
        self.assertEqual(res_prior["label"], "NOINFO")
        self.assertIn("origin_prior_work", res_prior["multi_dim_checks"][0]["issues"])

        # 5. Species mismatch blocked
        ctx_mouse = _sample_context(species_text="mouse", claim="Drug A increases marker B in human cells.")
        chk_sp = inspect_finding_for_claim(ctx_mouse["claim"], parse(ctx_mouse["claim"]), "1001/f1", ctx_mouse["findings"]["1001/f1"], ctx_mouse)
        self.assertIn("species_mismatch", chk_sp["issues"])

        # 6. Raw get_finding NOT_SIGNIFICANT blocks decisive verdict
        raw_ns = {"relation": {"modality": "ASSERTED", "significance": "NOT_SIGNIFICANT"}, "measurements": []}
        res_ns = GraphFactVerifier(client=_FakeGraphFactClient(_sample_context(), raw_finding=raw_ns)).verify(
            "Drug A increases marker B in human cells."
        )
        self.assertEqual(res_ns["label"], "NOINFO")
        self.assertIn("not_significant", res_ns["multi_dim_checks"][0]["issues"])

    def test_no_candidates_and_llm_validation_fallback(self):
        # NO_CANDIDATES returns valid NOINFO answer passing validate_answer
        v_empty = GraphFactVerifier(client=_FakeGraphFactClient(_sample_context(), status="NO_CANDIDATES"))
        res_empty = v_empty.verify("Unrelated claim.")
        self.assertEqual(res_empty["label"], "NOINFO")
        self.assertEqual(res_empty["graphfact"]["status"], "NO_CANDIDATES")
        self.assertEqual(res_empty["citation_validation"]["status"], "PASSED")

        # LLM returning invalid fabricated citation must fall back cleanly to local GraphFact verdict
        ctx = _sample_context()
        v_llm = GraphFactVerifier(client=_FakeGraphFactClient(ctx), model="mock-llm")
        bad_model_answer = {
            "label": "CONTRADICT",
            "explanation_zh": "伪造引文。",
            "citations": [{"kind": "finding", "finding_id": "9999/f99", "doc_id": 1001, "sentence_ids": [2], "reason_zh": "错"}],
            "limitations_zh": [],
        }
        with patch("kgverify.llm._complete", return_value=bad_model_answer):
            res = v_llm.verify(ctx["claim"])
        self.assertEqual(res["method"], "rules")
        self.assertEqual(res["label"], "SUPPORT")
        self.assertTrue(res["warning"])
        self.assertEqual(res["citation_validation"]["status"], "PASSED")

    def test_http_server_with_graphfact_verifier(self):
        ctx = _sample_context()
        engine = GraphFactVerifier(client=_FakeGraphFactClient(ctx))
        server = make_server(engine, 0)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            base = f"http://127.0.0.1:{server.server_port}"
            info = json.loads(urllib.request.urlopen(base + "/api/info").read())
            self.assertTrue(info["graphfact"])
            self.assertEqual(info["findings"], 48275)

            req = urllib.request.Request(
                base + "/api/verify",
                json.dumps({"claim": ctx["claim"]}).encode("utf-8"),
                {"Content-Type": "application/json"},
            )
            res = json.loads(urllib.request.urlopen(req).read())
            self.assertEqual(res["label"], "SUPPORT")
            self.assertEqual(res["citation_validation"]["status"], "PASSED")

            req_ctx = urllib.request.Request(
                base + "/api/verify-context",
                json.dumps({"context": ctx}).encode("utf-8"),
                {"Content-Type": "application/json"},
            )
            res_ctx = json.loads(urllib.request.urlopen(req_ctx).read())
            self.assertEqual(res_ctx["label"], "SUPPORT")
            self.assertEqual(res_ctx["answer"]["citations"][0]["finding_id"], "1001/f1")
        finally:
            server.shutdown()
            server.server_close()

    @unittest.skipUnless(
        importlib.util.find_spec("onnxruntime")
        and Path("data/nli/model_qint8_arm64.onnx").exists()
        and Path("examples/graphfact_context.json").exists(),
        "未安装本地语义模型或缺少 GraphFact 示例上下文",
    )
    def test_real_graphfact_apoe4_example_context_semantic(self):
        ctx = json.loads(Path("examples/graphfact_context.json").read_text(encoding="utf-8"))
        res = GraphFactVerifier(semantic=True).verify_context(ctx)
        self.assertEqual(res["label"], "SUPPORT")
        self.assertEqual(res["citation_validation"]["status"], "PASSED")
        self.assertEqual(res["citation_validation"]["finding_citations"], 1)
        cite = res["answer"]["citations"][0]
        self.assertEqual(cite["kind"], "finding")
        self.assertEqual(cite["finding_id"], "4709641/f5")
        self.assertEqual(cite["doc_id"], 4709641)
        self.assertEqual(cite["sentence_ids"], [1, 3])
