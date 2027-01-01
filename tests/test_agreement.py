"""The agreement harness: the statistic, the control, and the judge proof that uses them.

A judge metric is only as good as the number next to it, so the number is tested first. Perfect
agreement has to score 1, a judge that never changes its mind has to score 0 whatever the set looks
like, and the interval has to bracket the point estimate. If any of those is wrong, every agreement
number the package publishes is decoration.
"""
import json
import tempfile
import unittest
from pathlib import Path

from assay import agreement, judges, metrics as metrics_mod, proof as proof_mod

ROOT = Path(__file__).resolve().parent.parent


class KappaTest(unittest.TestCase):
    def test_perfect_agreement_is_one(self):
        self.assertEqual(agreement.kappa([True, False, True], [True, False, True]), 1.0)

    def test_a_judge_that_never_changes_its_mind_scores_zero(self):
        # the whole reason kappa is here: 70% agreement with a set that is 70% positive is chance
        labels = [True] * 7 + [False] * 3
        self.assertAlmostEqual(agreement.kappa([True] * 10, labels), 0.0)

    def test_a_known_confusion_has_a_known_kappa(self):
        # 8 agree of 10; metric says yes 5/10, labels say yes 5/10; chance = .5 -> kappa = .6
        metric = [True] * 5 + [False] * 5
        label = [True] * 4 + [False] + [True] + [False] * 4
        self.assertAlmostEqual(agreement.measure(metric, label).po, 0.8)
        self.assertAlmostEqual(agreement.kappa(metric, label), 0.6)

    def test_the_interval_brackets_the_point_estimate(self):
        metric = [True, False] * 25
        label = [True] * 30 + [False] * 20
        a = agreement.measure(metric, label)
        self.assertLessEqual(a.po_lo, a.po)
        self.assertGreaterEqual(a.po_hi, a.po)
        self.assertLessEqual(a.kappa_lo, a.kappa)
        self.assertGreaterEqual(a.kappa_hi, a.kappa)

    def test_a_bar_is_cleared_only_by_the_numbers_it_names(self):
        a = agreement.measure([True, False, True, False], [True, False, True, True])
        self.assertTrue(a.clears({"agreement": 0.7, "kappa": 0.5}))
        self.assertFalse(a.clears({"agreement": 0.7, "kappa": 0.9}))


class JudgeProofTest(unittest.TestCase):
    """The judge metric's proof, driven by a recording instead of a model."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.module = metrics_mod.discover()["faithfulness_judge"]
        self.cases = Path(self.tmp) / "labelled.jsonl"
        rows = []
        for i in range(6):
            rows.append({"id": "c%d" % i, "question": "q", "answer": "a %d" % i,
                         "sources": [{"id": "1", "text": "s"}],
                         "label": i % 2 == 0})
        self.cases.write_text("\n".join(json.dumps(r) for r in rows) + "\n")
        self.was = dict(self.module.PROOF)
        self.module.PROOF["labelled"] = str(self.cases)

    def tearDown(self):
        self.module.PROOF.clear()
        self.module.PROOF.update(self.was)
        self.module.__dict__.pop("judge", None)

    def recording(self, verdicts):
        path = Path(self.tmp) / "recorded.jsonl"
        path.write_text("\n".join(json.dumps({"id": "c%d" % i, "verdict": v, "reason": "r"})
                                  for i, v in enumerate(verdicts)) + "\n")
        return judges.RecordedJudge(path)

    def test_a_judge_that_matches_the_labels_clears_the_bar(self):
        self.module.judge = self.recording([True, False, True, False, True, False])
        p = proof_mod.run("faithfulness_judge", ROOT, self.module)
        claim = [c for c in p.claims if c["id"].endswith("-agreement")][0]
        self.assertEqual(claim["verdict"], "supported")
        self.assertEqual(claim["coverage"]["n"], 6)
        self.assertAlmostEqual(p.numbers["kappa"], 1.0)

    def test_a_judge_that_misses_the_bar_is_refuted_not_reported(self):
        self.module.judge = self.recording([True] * 6)
        p = proof_mod.run("faithfulness_judge", ROOT, self.module)
        claim = [c for c in p.claims if c["id"].endswith("-agreement")][0]
        self.assertEqual(claim["verdict"], "refuted")

    def test_the_constant_judge_control_always_scores_zero(self):
        self.module.judge = self.recording([True, False] * 3)
        p = proof_mod.run("faithfulness_judge", ROOT, self.module)
        control = [c for c in p.claims if c["id"].endswith("-control-constant")][0]
        self.assertEqual(control["verdict"], "supported")
        self.assertAlmostEqual(control["evidence"]["kappa"], 0.0)

    def test_with_no_judge_the_claim_is_unproven_and_says_why(self):
        p = proof_mod.run("faithfulness_judge", ROOT, self.module)
        claim = [c for c in p.claims if c["id"].endswith("-agreement")][0]
        self.assertEqual(claim["verdict"], "unproven")
        self.assertIn("no judge is configured", claim["claim"])
        self.assertTrue(p.not_attempted)


class JudgesTest(unittest.TestCase):
    def test_a_model_judge_is_not_invented_from_nothing(self):
        self.assertIsNone(judges.ModelJudge.from_env())

    def test_a_recording_with_no_verdict_for_a_case_refuses(self):
        path = Path(tempfile.mkdtemp()) / "r.jsonl"
        path.write_text(json.dumps({"id": "a", "verdict": True}) + "\n")
        with self.assertRaises(judges.NotConfigured):
            judges.RecordedJudge(path).verdict("q", "a", [], case_id="b")


if __name__ == "__main__":
    unittest.main()
