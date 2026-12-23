import unittest
from pathlib import Path

from kgverify.io import load, rows
from kgverify.retrieval import Index


ROOT = Path(__file__).resolve().parents[1]


def document(doc_id, title, *abstract):
    return {"doc_id": doc_id, "title": title, "abstract": list(abstract)}


def finding(key, doc_id, subject, obj, *, aliases=()):
    return {
        "id": key,
        "doc_id": doc_id,
        "sent_id": 0,
        "subject": subject,
        "relation": "associate",
        "object": obj,
        "subject_aliases": list(aliases),
        "object_aliases": [],
        "conditions": [],
        "numbers": [],
    }


class RetrievalTests(unittest.TestCase):
    def test_signed_markers_keep_polarity_in_text_and_graph(self):
        docs = {
            1: document(1, "First study", "CD4− cells were counted."),
            2: document(2, "Second study", "CD4⁺ cells were counted."),
            3: document(3, "Third study", "CD4-bearing cells were counted."),
        }
        graph = [
            finding("f1", 1, "CD4− cells", "counts"),
            finding("f2", 2, "CD4⁺ cells", "changes"),
            finding("f3", 3, "CD4-bearing cells", "proportions"),
        ]
        index = Index(docs, graph)
        for claim, expected in (("CD4+", 2), ("CD4-", 1), ("CD4⁻", 1), ("CD4–", 1), ("CD4", 3)):
            with self.subTest(claim=claim):
                self.assertEqual([hit["doc_id"] for hit in index.search(claim, 10)], [expected])
        hits = index.search("CD4+ cells", 10)
        self.assertEqual(hits[0]["doc_id"], 2)
        self.assertEqual(hits[0]["scores"]["graph"], 0.57)
        self.assertTrue(all(hit["scores"]["graph"] == 0.0 for hit in hits[1:]))

    def test_derivational_forms_match_without_breaking_alphanumeric_identifiers(self):
        docs = {
            1: document(1, "Receptor report", "QX7R was activated during treatments."),
            2: document(2, "Another report", "QX7 was activated during treatments."),
        }
        hits = Index(docs, []).search("QX7R activation", 10)
        self.assertEqual([hit["doc_id"] for hit in hits], [1])
        hits = Index(docs, []).search("QX7R treatment", 10)
        self.assertEqual([hit["doc_id"] for hit in hits], [1])

    def test_rare_body_term_supports_recall_when_other_query_terms_are_absent(self):
        docs = {
            doc_id: document(doc_id, "Study report", "The population was examined.")
            for doc_id in range(1, 12)
        }
        docs[12] = document(12, "Additional report", "The population contained mangroves.")
        index = Index(docs, [])
        self.assertEqual([hit["doc_id"] for hit in index.search("Mangrove recruitment", 10)], [12])
        self.assertEqual(index.search("Population recruitment", 10), [])

    def test_abstract_context_recalls_locally_anchored_sentences(self):
        docs = {
            1: document(1, "Study", "The dosage varied.", "The response increased.", "Participants enrolled."),
            2: document(2, "Study", "Dosage increased."),
            3: document(3, "Study", "The dosage varied."),
        }
        hits = Index(docs, []).search("Dosage increased", 10)
        self.assertEqual((hits[0]["doc_id"], hits[0]["sent_id"]), (2, 0))
        self.assertEqual({(hit["doc_id"], hit["sent_id"]) for hit in hits[1:]}, {(1, 0), (1, 1)})

    def test_rare_partial_entity_match_does_not_seed_graph_expansion(self):
        docs = {
            1: document(1, "First report", "Results were reported."),
            2: document(2, "Second report", "Measurements were repeated."),
            3: document(3, "Third report", "Observations were recorded."),
        }
        graph = [
            finding("f1", 1, "QX7R receptor", "Adaptive response"),
            finding("f2", 2, "Adaptive response", "Temperature change"),
            finding("f3", 3, "QX7 receptor", "Unrelated response"),
        ]
        index = Index(docs, graph)
        partial = index.search("QX7R", 10)
        exact = index.search("QX7R receptor", 10)
        self.assertEqual([hit["doc_id"] for hit in partial], [1])
        self.assertEqual(partial[0]["scores"]["text"], 0.0)
        self.assertGreater(partial[0]["scores"]["graph"], 0.0)
        self.assertLess(partial[0]["scores"]["graph"], exact[0]["scores"]["graph"])
        self.assertEqual([hit["doc_id"] for hit in exact], [1, 2])

    def test_title_complements_sentence_and_inflections_match(self):
        docs = {
            1: document(1, "Cortisol in astronauts", "Cortisol was measured.", "Levels were unchanged."),
            2: document(2, "Cortisol in swimmers", "Cortisol was measured."),
            3: document(3, "Astronauts", "Energy expenditure was measured."),
        }
        index = Index(docs, [])
        hits = index.search("An astronaut's cortisol measurements", 10)
        self.assertEqual(hits[0]["doc_id"], 1)
        self.assertEqual(hits[0]["sent_id"], 0)
        self.assertGreater(hits[0]["scores"]["text"], 0.0)
        self.assertEqual(hits[0]["scores"]["graph"], 0.0)
        self.assertNotIn((1, 1), [(c["doc_id"], c["sent_id"]) for c in hits])

    def test_aliases_and_one_hop_use_graph_edges(self):
        docs = {
            1: document(1, "First trial", "Structured evidence was reported."),
            2: document(2, "Second trial", "Another result was observed."),
            3: document(3, "Third trial", "Results were replicated."),
            4: document(4, "Fourth trial", "Additional results were presented."),
        }
        direct = finding("f1", 1, "Alpha receptor", "Beta response", aliases=("ARX",))
        duplicate_sentence = finding("f2", 1, "Alpha receptor", "Kappa response", aliases=("ARX",))
        one_hop = finding("f3", 2, "Gamma treatment", "Beta response")
        two_hops = finding("f4", 3, "Gamma treatment", "Delta response")
        unrelated = finding("f5", 4, "Beta population", "Omega response")
        graph = [direct, duplicate_sentence, one_hop, two_hops, unrelated]
        hits = Index(docs, graph).search("ARX", 10)
        self.assertEqual([c["doc_id"] for c in hits], [1, 2])
        self.assertEqual(hits[0]["findings"], [direct, duplicate_sentence])
        self.assertTrue(all(c["scores"]["text"] == 0.0 for c in hits))
        self.assertGreater(hits[0]["scores"]["graph"], hits[1]["scores"]["graph"])
        self.assertGreater(hits[1]["scores"]["graph"], 0.0)
        self.assertEqual(Index(docs, graph).search("PARX", 10), [])

    def test_shared_alias_can_connect_adjacent_findings(self):
        docs = {
            1: document(1, "First trial", "Structured evidence was reported."),
            2: document(2, "Second trial", "Another result was observed."),
        }
        direct = finding("f1", 1, "Alpha receptor", "Beta response", aliases=("ARX",))
        direct["object_aliases"] = ["BRX"]
        adjacent = finding("f2", 2, "Beta pathway response", "Gamma treatment", aliases=("BRX",))
        hits = Index(docs, [direct, adjacent]).search("ARX", 2)
        self.assertEqual([c["doc_id"] for c in hits], [1, 2])

    def test_combined_score_and_results_are_stable_and_bounded(self):
        docs = {
            3: document(3, "Biology", "Lithium binds the receptor."),
            1: document(1, "Biology", "Lithium binds the receptor.", "Lithium binds the receptor."),
            2: document(2, "Biology", "Lithium binds the receptor."),
        }
        graph = [finding("f1", 2, "Lithium", "receptor")]
        index = Index(docs, graph)
        claim = "Lithium binds the receptor"
        hits = index.search(claim, 3)
        self.assertEqual(hits, index.search(claim, 3))
        self.assertEqual(hits, Index(dict(reversed(list(docs.items()))), graph).search(claim, 3))
        self.assertEqual([(c["doc_id"], c["sent_id"]) for c in hits], [(2, 0), (1, 0), (1, 1)])
        self.assertEqual(set(hits[0]), {"doc_id", "sent_id", "title", "text", "findings", "score", "scores"})
        self.assertGreater(hits[0]["scores"]["text"], 0.0)
        self.assertGreater(hits[0]["scores"]["graph"], 0.0)
        self.assertEqual(hits[0]["text"], docs[2]["abstract"][0])
        for candidate in hits:
            self.assertGreater(candidate["score"], 0.0)
            for score in (candidate["score"], *candidate["scores"].values()):
                self.assertIsInstance(score, float)
                self.assertGreaterEqual(score, 0.0)
                self.assertLessEqual(score, 1.0)

    def test_no_candidates_for_empty_or_unrelated_query(self):
        index = Index({1: document(1, "Cortisol", "Cortisol was measured.")}, [])
        for claim in ("", "the and is", "orbital telescopes", "Cortisol observatories"):
            self.assertEqual(index.search(claim, 6), [])
        self.assertEqual(index.search("Cortisol", 0), [])
        self.assertEqual(Index({}, []).search("Cortisol", 6), [])

    def test_example_findings_rank_first(self):
        docs, graph = load(ROOT / "examples/corpus.jsonl", ROOT / "examples/findings.jsonl")
        index = Index(docs, graph)
        expected = [(5114940, 19), (5114940, 19), (5114940, 19), (3758260, 5), (4423401, 6)]
        claims = list(rows(ROOT / "examples/claims.jsonl"))
        self.assertEqual(len(expected), len(claims))
        for row, expected_sentence in zip(claims, expected):
            with self.subTest(claim=row["id"]):
                first = index.search(row["claim"], 6)[0]
                self.assertEqual((first["doc_id"], first["sent_id"]), expected_sentence)
                self.assertTrue(first["findings"])


if __name__ == "__main__":
    unittest.main()
