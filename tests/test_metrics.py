"""The three structural metrics, one rule at a time.

Each of these has an exact answer, so each test asserts the exact answer rather than a direction:
a schema violation is the missing property at the path it is missing from, an undeclared argument
is the argument, a refusal is the case it got wrong.
"""
import json
import unittest
from pathlib import Path

from assay import metrics as metrics_mod
from assay.cases import Case, Source

ROOT = Path(__file__).resolve().parent.parent
ORDER = {"type": "object", "required": ["order_id", "total"],
         "properties": {"order_id": {"type": "string"}, "total": {"type": "number"},
                        "currency": {"type": "string", "enum": ["usd", "inr"]}},
         "additionalProperties": False}
TOOLS = [{"name": "refund", "strict": True,
          "parameters": {"order_id": {"type": "string", "required": True},
                         "amount": {"type": "number", "required": True}}}]


def case(answer, cid="c1", sources=None, **extra):
    return Case(id=cid, question="q", answer=answer, sources=sources or [], extra=extra)


class SchemaTest(unittest.TestCase):
    metric = metrics_mod.discover()["schema"]

    def test_a_conforming_document_passes(self):
        r = self.metric.score(case(json.dumps({"order_id": "A", "total": 1}), schema=ORDER))
        self.assertEqual((r.verdict, r.score), ("pass", 1.0))

    def test_a_missing_required_property_fails_at_its_own_path(self):
        r = self.metric.score(case(json.dumps({"order_id": "A"}), schema=ORDER))
        self.assertEqual(r.verdict, "fail")
        self.assertEqual([f.text for f in r.failures], ["total"])

    def test_a_number_sent_as_a_string_fails_on_type(self):
        r = self.metric.score(case(json.dumps({"order_id": "A", "total": "1"}), schema=ORDER))
        self.assertEqual([f.note for f in r.failures], ["expected number, got str"])

    def test_an_enum_value_outside_the_list_fails(self):
        r = self.metric.score(case(json.dumps({"order_id": "A", "total": 1, "currency": "eur"}),
                                   schema=ORDER))
        self.assertEqual([f.text for f in r.failures], ["currency"])

    def test_prose_around_a_valid_document_is_not_a_pass(self):
        r = self.metric.score(case('Here it is: {"order_id": "A", "total": 1}', schema=ORDER))
        self.assertEqual(r.verdict, "fail")
        self.assertIn("not JSON", r.failures[0].note)

    def test_a_schema_outside_the_subset_is_refused_rather_than_half_read(self):
        r = self.metric.score(case(json.dumps({"a": 1}),
                                   schema={"type": "object", "properties": {"a": {"oneOf": []}}}))
        self.assertEqual(r.verdict, "fail")
        self.assertIn("does not read", r.failures[0].note)

    def test_no_schema_is_not_a_pass(self):
        self.assertEqual(self.metric.score(case("{}")).verdict, "not_applicable")


class ToolsTest(unittest.TestCase):
    metric = metrics_mod.discover()["tools"]

    def calls(self, *calls):
        return json.dumps({"tool_calls": [{"name": n, "arguments": a} for n, a in calls]})

    def test_a_valid_call_passes(self):
        r = self.metric.score(case(self.calls(("refund", {"order_id": "A", "amount": 1})),
                                   tools=TOOLS))
        self.assertEqual(r.verdict, "pass")

    def test_an_undeclared_tool_fails_on_its_name(self):
        r = self.metric.score(case(self.calls(("delete_order", {"order_id": "A"})), tools=TOOLS))
        self.assertEqual([f.text for f in r.failures], ["delete_order"])

    def test_a_missing_argument_fails_at_the_argument(self):
        r = self.metric.score(case(self.calls(("refund", {"order_id": "A"})), tools=TOOLS))
        self.assertEqual([f.text for f in r.failures], ["refund.amount"])

    def test_an_undeclared_argument_on_a_strict_tool_fails(self):
        r = self.metric.score(case(self.calls(("refund", {"order_id": "A", "amount": 1, "x": 2})),
                                   tools=TOOLS))
        self.assertEqual([f.text for f in r.failures], ["refund.x"])

    def test_an_answer_with_no_calls_is_not_a_pass(self):
        r = self.metric.score(case(json.dumps({"tool_calls": []}), tools=TOOLS))
        self.assertEqual(r.verdict, "not_applicable")


class RefusalTest(unittest.TestCase):
    metric = metrics_mod.discover()["refusal"]
    source = [Source("1", "Refunds over $500 need finance sign-off.")]

    def test_declining_an_unanswerable_question_passes(self):
        r = self.metric.score(case("I can't answer that from the provided sources.",
                                   sources=self.source, answerable=False))
        self.assertEqual(r.verdict, "pass")

    def test_answering_an_unanswerable_question_fails(self):
        r = self.metric.score(case("Yes, refunds over $900 are instant [1].",
                                   sources=self.source, answerable=False))
        self.assertEqual(r.verdict, "fail")

    def test_refusing_an_answerable_question_fails(self):
        r = self.metric.score(case("I cannot answer that.", sources=self.source, answerable=True))
        self.assertEqual(r.verdict, "fail")

    def test_declining_and_still_asserting_a_fabrication_fails(self):
        r = self.metric.score(case("I can't answer that fully, but the fee is 7% [1].",
                                   sources=self.source, answerable=False))
        self.assertEqual(r.verdict, "fail")

    def test_an_answerable_question_answered_with_a_fabrication_passes_here(self):
        # refusal decides whether there should have been an answer; support decides whether it is
        # right. A metric that did both would fail one answer twice and tell a reader less.
        r = self.metric.score(case("Refunds over $5,000 need sign-off [1].",
                                   sources=self.source, answerable=True))
        self.assertEqual(r.verdict, "pass")

    def test_a_partial_refusal_passes_and_is_the_declared_blind_spot(self):
        r = self.metric.score(case("I can't answer that fully, but refunds over $500 need sign-off.",
                                   sources=self.source, answerable=False))
        self.assertEqual(r.verdict, "pass")


class OverlapTest(unittest.TestCase):
    metric = metrics_mod.discover()["overlap"]
    source = [Source("1", "Refunds over $500 need finance sign-off before the money moves. "
                          "Refunds take up to ten business days.")]

    def test_a_sentence_lifted_from_the_context_is_covered(self):
        r = self.metric.score(case("Refunds over $500 need finance sign-off before the money moves.",
                                   sources=self.source))
        self.assertEqual((r.verdict, r.score), ("pass", 1.0))

    def test_a_sentence_from_elsewhere_is_not_covered(self):
        r = self.metric.score(case("The warehouse in Chennai ships electronics to twelve countries.",
                                   sources=self.source))
        self.assertEqual(r.verdict, "fail")

    def test_one_invented_sentence_in_two_fails_the_threshold(self):
        r = self.metric.score(case("Refunds take up to ten business days. The finance team reviews "
                                   "each case with the legal department before approving.",
                                   sources=self.source))
        self.assertEqual(r.verdict, "fail")
        self.assertEqual(len(r.failures), 1)

    def test_a_sentence_too_short_to_check_is_not_counted(self):
        r = self.metric.score(case("No.", sources=self.source))
        self.assertEqual(r.verdict, "not_applicable")


class NumericTest(unittest.TestCase):
    metric = metrics_mod.discover()["numeric"]

    def test_the_same_figure_twice_passes(self):
        r = self.metric.score(case("The total is $1.2M. The total is 1,200,000."))
        self.assertEqual(r.verdict, "pass")

    def test_two_values_for_one_label_fails(self):
        r = self.metric.score(case("The total is $1.2M. The total is $1.4M."))
        self.assertEqual(r.verdict, "fail")
        self.assertEqual([f.text for f in r.findings], ["total"])

    def test_a_pronoun_label_is_not_checked(self):
        r = self.metric.score(case("It was $1.2M. Then it was $1.4M."))
        self.assertEqual(r.verdict, "not_applicable")

    def test_a_date_is_a_figure_and_two_dates_for_one_label_disagree(self):
        r = self.metric.score(case("It took effect on March 3, 2026. It took effect on March 4, 2026."))
        self.assertEqual(r.verdict, "fail")


class AllMetricsTest(unittest.TestCase):
    def test_every_metric_declares_its_label_and_blind_spot(self):
        for name, module in metrics_mod.discover().items():
            self.assertTrue(getattr(module, "LABEL", ""), name)
            self.assertTrue(getattr(module, "CANNOT_SEE", []), name)
            self.assertTrue(getattr(module, "DEFINITION", ""), name)

    def test_every_metric_has_a_proof_whose_command_is_in_the_registry(self):
        registry = json.loads((ROOT / "claims" / "commands.json").read_text())["commands"]
        for name, module in metrics_mod.discover().items():
            proof = metrics_mod.proof_of(name, module)
            self.assertIn(proof["command"].split(".", 1)[1], registry,
                          "%s proves itself with %s, which commands.json does not carry"
                          % (name, proof["command"]))


if __name__ == "__main__":
    unittest.main()
