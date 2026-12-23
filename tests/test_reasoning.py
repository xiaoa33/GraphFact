import unittest

from kgverify.io import load, rows
from kgverify.reasoning import decide, parse


def candidate(text, *findings, doc=1, sent=0):
    return {"doc_id": doc, "sent_id": sent, "title": "Study", "text": text,
            "findings": list(findings), "score": 1.0, "scores": {"text": 1.0, "graph": 0.0}}


class ReasoningTests(unittest.TestCase):
    def judge(self, claim, *candidates):
        result = decide(claim, parse(claim), candidates)
        self.assertEqual(len(result["checks"]), len(candidates))
        self.assertTrue(result["reason"])
        if result["label"] == "NOINFO":
            self.assertEqual(result["citations"], [])
        return result

    def test_examples(self):
        docs, findings = load("examples/corpus.jsonl", "examples/findings.jsonl")
        candidates = [candidate(sentence, *(f for f in findings if (f["doc_id"], f["sent_id"]) == (doc_id, i)),
                                doc=doc_id, sent=i)
                      for doc_id, doc in docs.items() for i, sentence in enumerate(doc["abstract"])]
        for row, expected in zip(rows("examples/claims.jsonl"),
                                 ("SUPPORT", "CONTRADICT", "NOINFO", "SUPPORT", "SUPPORT")):
            with self.subTest(claim_id=row["id"]):
                self.assertEqual(self.judge(row["claim"], *candidates)["label"], expected)

    def test_direction_and_order(self):
        claim = "Exercise reduces blood pressure."
        for text, expected in (
            ("Exercise lowered blood pressure.", "SUPPORT"),
            ("Blood pressure was reduced by exercise.", "SUPPORT"),
            ("Exercise increased blood pressure.", "CONTRADICT"),
            ("Blood pressure increases exercise.", "NOINFO"),
            ("Exercise increased heart rate.", "NOINFO"),
            ("Exercise was associated with blood pressure.", "NOINFO"),
        ):
            with self.subTest(text=text):
                self.assertEqual(self.judge(claim, candidate(text))["label"], expected)
        self.assertEqual(self.judge("CD4+ cells increase inflammation.",
                                    candidate("CD4- cells increase inflammation."))["label"], "NOINFO")

    def test_negation_differs_from_statistical_uncertainty(self):
        claim = "Exercise reduces blood pressure."
        for text, expected in (
            ("Exercise did not reduce blood pressure.", "CONTRADICT"),
            ("Exercise never reduced blood pressure.", "CONTRADICT"),
            ("Exercise did not increase blood pressure.", "NOINFO"),
            ("Exercise had no effect on blood pressure.", "CONTRADICT"),
            ("Exercise did not significantly reduce blood pressure.", "NOINFO"),
            ("There was no evidence that exercise reduced blood pressure.", "NOINFO"),
            ("Exercise may reduce blood pressure.", "NOINFO"),
        ):
            with self.subTest(text=text):
                self.assertEqual(self.judge(claim, candidate(text))["label"], expected)

    def test_statistical_significance_requires_a_statement_about_the_effect(self):
        claim = "Annealing significantly decreases tensile strength."
        for text, expected in (
            ("Annealing lowered tensile strength.", "NOINFO"),
            ("Annealing reduced tensile strength (p = .01).", "NOINFO"),
            ("Annealing (statistically significant) lowered tensile strength.", "NOINFO"),
            ("Annealing statistically significantly reduced tensile strength.", "SUPPORT"),
            ("Annealing lowered tensile strength significantly.", "SUPPORT"),
            ("Annealing led to a statistically significant decrease in tensile strength.", "SUPPORT"),
            ("Annealing reduced tensile strength (statistically significant; p = .01).", "SUPPORT"),
            ("Annealing significantly increased tensile strength.", "CONTRADICT"),
            ("Annealing lowered tensile strength (not significant).", "NOINFO"),
        ):
            with self.subTest(text=text):
                self.assertEqual(self.judge(claim, candidate(text))["label"], expected)
        plain = "Annealing decreases tensile strength."
        for text in (
            "Annealing did not markedly reduce tensile strength.",
            "Annealing did not also significantly reduce tensile strength.",
            "Annealing didn't significantly reduce tensile strength.",
            "Annealing had no measurable effect on tensile strength.",
            "Annealing produced a nonsignificant reduction in tensile strength.",
        ):
            with self.subTest(text=text):
                self.assertEqual(self.judge(plain, candidate(text))["label"], "NOINFO")

    def test_parenthetical_qualifiers_are_preserved(self):
        claim = "At high humidity, coating reduces corrosion compared with polishing."
        text = "Coating (at high humidity) reduced corrosion (compared to polishing; p=.02)."
        self.assertEqual(parse(text)["conditions"], ["at high humidity", "compared to polishing"])
        self.assertEqual(parse(text)["numbers"], ["p=.02"])
        self.assertEqual(self.judge(claim, candidate(text))["label"], "SUPPORT")
        for altered in (text.replace("high", "low"), text.replace("polishing", "waxing"),
                        text.replace("(at high humidity) ", ""),
                        text.replace("p=.02", "p=.02; humidity subgroups differed")):
            with self.subTest(text=altered):
                self.assertEqual(self.judge(claim, candidate(altered))["label"], "NOINFO")
        narrowed = "Coating reduced corrosion (at 38°C; p=.02)."
        self.assertEqual(self.judge("Coating reduces corrosion.", candidate(narrowed))["label"], "NOINFO")
        dose = "Coating (5 mg) reduced corrosion (p=.02)."
        self.assertEqual(parse(dose)["conditions"], ["5 mg"])
        self.assertEqual(self.judge("Coating reduces corrosion.", candidate(dose))["label"], "NOINFO")
        p_claim = "Coating reduced corrosion (p ≤ .03)."
        self.assertEqual(self.judge(p_claim, candidate("Coating reduced corrosion (p <= 3e-2)."))["label"], "SUPPORT")
        self.assertEqual(self.judge(p_claim, candidate("Coating reduced corrosion (p = 0.03)."))["label"], "NOINFO")

    def test_negated_forms_preserve_the_predicate_and_its_scope(self):
        claim = "Coating reduces corrosion."
        for text, expected in (
            ("Corrosion wasn't reduced by coating.", "CONTRADICT"),
            ("Corrosion has been reduced by coating.", "SUPPORT"),
            ("Corrosion was unaffected by coating.", "CONTRADICT"),
            ("Coating never altered corrosion.", "CONTRADICT"),
            ("Coating did not have any effect on corrosion.", "CONTRADICT"),
            ("Coating did not have no effect on corrosion.", "NOINFO"),
            ("Coating did not reduce corrosion (in salt water).", "NOINFO"),
            ("Coating did not reduce corrosion or wear.", "NOINFO"),
            ("It was not shown that coating reduced corrosion.", "NOINFO"),
            ("Coating cannot reduce corrosion.", "NOINFO"),
        ):
            with self.subTest(text=text):
                self.assertEqual(self.judge(claim, candidate(text))["label"], expected)
        self.assertEqual(self.judge("Coating is not associated with corrosion.",
                                    candidate("Coating was positively associated with corrosion."))["label"],
                         "CONTRADICT")

    def test_entity_matching_keeps_roles_modifiers_and_symbols(self):
        claim = "The optical sensor increases detection rates."
        for text, expected in (
            ("Optical sensors increased the detection rate.", "SUPPORT"),
            ("Optical sensors were found to increase detection rates.", "SUPPORT"),
            ("Optical sensors increased detection rates in low light.", "NOINFO"),
            ("Infrared optical sensors increased detection rates.", "NOINFO"),
            ("Optical sensors increased false detection rates.", "NOINFO"),
            ("Detection rates increased optical sensors.", "NOINFO"),
            ("Optical sensors increased detection rate and sensitivity.", "NOINFO"),
        ):
            with self.subTest(text=text):
                self.assertEqual(self.judge(claim, candidate(text))["label"], expected)
        claim = "OC decreases corrosion."
        self.assertEqual(self.judge(claim, candidate("Organic coating (OC) reduced corrosion."))["label"], "SUPPORT")
        self.assertEqual(self.judge(claim, candidate("Metallic coating (OC) reduced corrosion."))["label"], "NOINFO")
        self.assertEqual(self.judge("Organic coating (OC) decreases corrosion.",
                                    candidate("Oxide coating (OC) reduced corrosion."))["label"], "NOINFO")
        self.assertEqual(self.judge("Na+ increases conductivity.",
                                    candidate("Na- increases conductivity."))["label"], "NOINFO")
        self.assertEqual(self.judge("The salt/solvent ratio increases conductivity.",
                                    candidate("The salt-solvent ratio increases conductivity."))["label"], "NOINFO")

    def test_population_comparator_and_time(self):
        claim = "In mice, exercise reduces blood pressure after 2 weeks compared to rest."
        text = "Exercise reduced blood pressure in mice after 2 weeks compared with rest."
        self.assertEqual(self.judge(claim, candidate(text))["label"], "SUPPORT")
        for altered in (text.replace("mice", "rats"), text.replace("rest", "placebo"),
                        text.replace("2 weeks", "4 weeks"), "Exercise reduced blood pressure."):
            with self.subTest(text=altered):
                self.assertEqual(self.judge(claim, candidate(altered))["label"], "NOINFO")
        self.assertEqual(self.judge("Exercise reduces blood pressure.", candidate(text))["label"], "NOINFO")

    def test_measurements_preserve_value_scope_and_role(self):
        claim = "Exercise reduced mortality by 5% in rats."
        self.assertEqual(parse(claim)["conditions"], ["in rats"])
        self.assertEqual(parse(claim)["numbers"], ["by 5%"])
        self.assertEqual(self.judge(claim, candidate("Exercise decreased mortality by 5.0% in rats."))["label"], "SUPPORT")
        self.assertEqual(self.judge(claim, candidate("Exercise decreased mortality by 5 percent in rats."))["label"], "SUPPORT")
        for text in ("Exercise decreased mortality to 5% in rats.", "Exercise decreased mortality by 5% in mice.",
                     "Exercise decreased mortality by 15% in rats.", "Exercise decreased mortality in rats (p=0.05)."):
            with self.subTest(text=text):
                self.assertEqual(self.judge(claim, candidate(text))["label"], "NOINFO")
        ratio_claim = "Exercise reduced mortality (HR 0.80)."
        self.assertEqual(self.judge(ratio_claim, candidate("Exercise decreased mortality (HR=0.8)."))["label"], "SUPPORT")
        self.assertEqual(self.judge(ratio_claim, candidate("Exercise decreased mortality (RR 0.8)."))["label"], "NOINFO")

    def test_graph_aliases_require_sentence_verification(self):
        claim = "TNF increases inflammation."
        finding = {"subject": "tumor necrosis factor", "subject_aliases": ["TNF"], "relation": "increase",
                   "object": "inflammatory response", "object_aliases": ["inflammation"]}
        text = "Tumor necrosis factor increased the inflammatory response."
        self.assertEqual(self.judge(claim, candidate(text, finding))["label"], "SUPPORT")
        for mismatched in (text.replace("increased", "reduced"), "Inflammatory response increased tumor necrosis factor.",
                           "TNF was studied for inflammatory response."):
            with self.subTest(text=mismatched):
                self.assertEqual(self.judge(claim, candidate(mismatched, finding))["label"], "NOINFO")
        self.assertEqual(self.judge(claim, candidate("TNF reduced inflammation.", finding))["label"], "CONTRADICT")
        wrong_scope = {**finding, "conditions": ["in mice"]}
        self.assertEqual(self.judge(claim, candidate(text, wrong_scope))["label"], "NOINFO")

    def test_conflicting_candidates_and_citation_indices(self):
        claim = "Exercise reduces blood pressure."
        irrelevant = candidate("Sleep reduces blood pressure.")
        support = candidate("Exercise lowers blood pressure.", doc=9, sent=17)
        contradict = candidate("Exercise increases blood pressure.", doc=32, sent=20)
        self.assertEqual(self.judge(claim, irrelevant, support)["citations"], [1])
        result = self.judge(claim, irrelevant, support, contradict)
        self.assertEqual(result["label"], "NOINFO")
        self.assertIn("支持与反驳", result["reason"])
        mixed = candidate("Exercise lowers blood pressure in mice but increases it in humans.")
        self.assertEqual(self.judge(claim, mixed)["label"], "NOINFO")


if __name__ == "__main__":
    unittest.main()
