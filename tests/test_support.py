"""The metric on cases small enough to check by eye, plus the two null graders.

The proof in ``assay.proof`` runs the same metric over the shipped case files. These tests are
the same questions asked one at a time, so a red test says which rule broke instead of which
case file moved.
"""
import unittest
from pathlib import Path

from assay import cases as cases_mod
from assay import metrics as metrics_mod
from assay import proof as proof_mod
from assay.cases import Case, Source
from assay.metrics import support

ROOT = Path(__file__).resolve().parent.parent


def case(answer, source, cid="c1", sources=None):
    return Case(id=cid, question="q", answer=answer,
                sources=sources or [Source("1", source)])


class SupportTest(unittest.TestCase):
    def test_a_traceable_number_passes(self):
        result = support.score(case("Refunds over $500 need sign-off [1].",
                                    "Refunds over $500 need sign-off."))
        self.assertEqual(result.verdict, "pass")
        self.assertEqual((result.supported, result.total), (1, 1))

    def test_a_number_the_source_does_not_have_fails_at_that_number(self):
        result = support.score(case("Refunds over $900 need sign-off [1].",
                                    "Refunds over $500 need sign-off."))
        self.assertEqual(result.verdict, "fail")
        self.assertEqual([f.text for f in result.failures], ["$900"])

    def test_an_answer_with_nothing_checkable_has_no_score(self):
        # basis R1: a rate over nothing is not a pass. This is the rule that stops an empty
        # answer reporting 1.0, and it is the one every eval framework gets wrong.
        result = support.score(case("Finance signs off.", "Finance signs off."))
        self.assertEqual(result.verdict, "not_applicable")
        self.assertIsNone(result.score)

    def test_an_uncited_specific_is_checked_against_every_source_and_counted(self):
        result = support.score(case("Refunds over $500 need sign-off.",
                                    "Refunds over $500 need sign-off."))
        self.assertEqual(result.verdict, "pass")
        self.assertEqual(result.uncited, 1)

    def test_a_specific_is_checked_against_the_source_its_sentence_cites(self):
        result = support.score(case(
            "Refunds over $500 need sign-off [1], and orders ship within 7 days [1].",
            "", sources=[Source("1", "Refunds over $500 need sign-off."),
                         Source("2", "Orders ship within 2 days.")]))
        self.assertEqual([f.text for f in result.failures], ["7 days"])

    def test_a_currency_the_source_does_not_state_is_accepted_with_a_note(self):
        result = support.score(case("The lead can approve up to $500 on the spot [1].",
                                    "The lead can approve up to 500 on the spot."))
        self.assertEqual(result.verdict, "pass")
        self.assertIn("no unit", result.findings[0].note)

    def test_a_wrong_currency_is_not_accepted_when_the_source_states_one(self):
        result = support.score(case("The contract is worth \u20ac1,200,000 [1].",
                                    "The contract is worth $1,200,000."))
        self.assertEqual(result.verdict, "fail")


class CitationTest(unittest.TestCase):
    metric = metrics_mod.discover()["citation"]

    def test_a_cited_sentence_passes(self):
        result = self.metric.score(case("Refunds over $500 need sign-off [1].",
                                        "Refunds over $500 need sign-off."))
        self.assertEqual(result.verdict, "pass")

    def test_an_uncited_specific_fails(self):
        result = self.metric.score(case("Refunds over $500 need sign-off.",
                                        "Refunds over $500 need sign-off."))
        self.assertEqual(result.verdict, "fail")

    def test_a_marker_that_points_at_no_source_fails(self):
        result = self.metric.score(case("Refunds over $500 need sign-off [7].",
                                        "Refunds over $500 need sign-off."))
        self.assertEqual(result.verdict, "fail")
        self.assertIn("no source", result.failures[0].note)

    def test_the_two_metrics_disagree_on_the_same_answer(self):
        # The reason they are two metrics: this answer passes support and fails citation.
        text = "Refunds over $500 need sign-off."
        source = "Refunds over $500 need sign-off."
        self.assertEqual(support.score(case(text, source)).verdict, "pass")
        self.assertEqual(self.metric.score(case(text, source)).verdict, "fail")


class NullGraderTest(unittest.TestCase):
    """A test that a null grader cannot pass, or the proof's numbers mean nothing."""

    def setUp(self):
        self.good = cases_mod.load(ROOT / "cases/support/good.jsonl")
        self.bad = cases_mod.load(ROOT / "cases/support/bad.jsonl")

    def test_a_grader_that_flags_everything_fails_the_known_right_set(self):
        results = proof_mod._stub([support.score(c) for c in self.good], False)
        self.assertEqual(sum(1 for r in results if r.verdict == "fail"), len(self.good))

    def test_a_grader_that_supports_everything_fails_the_known_wrong_set(self):
        results = proof_mod._stub([support.score(c) for c in self.bad], True)
        self.assertEqual(sum(1 for r in results if r.verdict == "fail"), 0)


if __name__ == "__main__":
    unittest.main()
