"""The checker: the rule that makes a proof structural instead of a promise.

These are the tests that matter to a reader who does not trust a convention. Each one builds a
copy of the package, breaks one thing, and asserts the checker refuses it. If the checker cannot
be made red, every other green in this repository is a green nobody has tested.
"""
import argparse
import contextlib
import io
import json
import shutil
import tempfile
import unittest
from pathlib import Path

import assay.cli as cli
from assay.cli import check

ROOT = Path(__file__).resolve().parent.parent


class CheckTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.root = Path(self.tmp) / "assay"
        shutil.copytree(ROOT, self.root, ignore=shutil.ignore_patterns(
            "__pycache__", "*.pyc", ".git"))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_the_package_that_ships_is_proved(self):
        code, lines = check(self.root, run_ids=False)
        self.assertEqual(code, 0, "\n".join(lines))
        self.assertTrue(any("proved" in line for line in lines))

    def test_a_metric_with_no_proof_is_refused(self):
        (self.root / "assay" / "metrics" / "vibes.py").write_text(
            'NAME = "vibes"\n\n\ndef score(case, threshold=1.0):\n    raise NotImplementedError\n')
        code, lines = check(self.root, run_ids=False)
        self.assertEqual(code, 1)
        self.assertTrue(any("vibes" in line and "no proof" in line for line in lines),
                        "\n".join(lines))

    def test_a_metric_whose_case_file_is_empty_is_refused(self):
        # basis R1 applied to the package: a proof over no cases is a rate over nothing.
        (self.root / "cases" / "support" / "good.jsonl").write_text("")
        code, lines = check(self.root, run_ids=False)
        self.assertEqual(code, 1)
        self.assertTrue(any("rate over nothing" in line for line in lines), "\n".join(lines))

    def test_a_claim_set_that_no_longer_matches_the_proof_is_refused(self):
        path = self.root / "claims" / "proof-support.json"
        payload = json.loads(path.read_text())
        payload["claims"][0]["verdict"] = "refuted"
        path.write_text(json.dumps(payload, indent=1))
        code, lines = check(self.root, run_ids=False)
        self.assertEqual(code, 1)
        self.assertTrue(any("does not match the proof that just ran" in line for line in lines),
                        "\n".join(lines))

    def test_a_metric_whose_proof_fails_is_refused(self):
        # A known-wrong case whose defect is not in it: the answer is faithful, so the metric
        # passes it, and the detection claim goes red. The proof is allowed to fail.
        (self.root / "cases" / "support" / "bad.jsonl").write_text(
            (ROOT / "cases" / "support" / "bad.jsonl").read_text()
            + json.dumps({"id": "bad-99-not-actually-wrong", "question": "q",
                          "answer": "Refunds over $500 need sign-off [1].",
                          "sources": [{"id": "1", "text": "Refunds over $500 need sign-off."}],
                          "defect": "nothing: this case is right and is in the wrong file",
                          "expect_unsupported": "$500"}) + "\n")
        code, lines = check(self.root, run_ids=False)
        self.assertEqual(code, 1, "\n".join(lines))
        self.assertTrue(any("support-detections" in line for line in lines), "\n".join(lines))

    def test_a_refusal_is_a_verdict_not_a_traceback(self):
        # A reviewer's finding: the exit code and the message were right and a Python traceback
        # was printed above them, because the package summary was built after the refusal.
        (self.root / "assay" / "metrics" / "vibes.py").write_text('NAME = "vibes"\n')
        args = argparse.Namespace(root=str(self.root), no_run_ids=True, json=False)
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.cmd_check(args)
        self.assertEqual(code, 1)
        self.assertNotIn("Traceback", err.getvalue(), err.getvalue())
        self.assertIn("the package is not proved", out.getvalue())
        self.assertIn("vibes", out.getvalue())

    def test_the_count_line_carries_its_denominator(self):
        # A record can only name a line that carries the denominator, and the checker used to
        # print a line per metric and no count anywhere, which is why three claims could not be
        # stated. The denominator is the same len(metrics) that decides the exit code.
        from assay import metrics as metrics_mod
        code, lines = check(ROOT, run_ids=False)
        counted = [line.strip() for line in lines if "metrics proved" in line]
        self.assertEqual(len(counted), 1, "\n".join(lines))
        self.assertIn("of %d metrics proved" % len(metrics_mod.discover()), counted[0])

    def test_the_claim_set_cites_the_count_line(self):
        # the family's rule, applied here: the claim says what a printed line says, and the line
        # carries the denominator, so a reader can run the command and compare.
        code, lines = check(ROOT, run_ids=False)
        counted = [line.strip() for line in lines if "metrics proved" in line][0]
        claims = json.loads((ROOT / "claims" / "basis.json").read_text(
            encoding="utf-8"))["claims"]
        citing = [c["id"] for c in claims if counted in c["basis"]]
        self.assertTrue(citing, "no claim in the package set cites %r" % counted)

    def test_a_missing_reader_is_a_named_gap_not_a_red(self):
        # The command ids run `python3`, which is not always the interpreter running the check.
        # When the reader is missing there, the ids are a named gap with the install line rather
        # than a red: every metric above was proved without it, and a package whose own proofs
        # need another repository installed first is a package a stranger cannot run.
        was = cli.PYTHON
        cli.PYTHON = "python3-not-installed-here"
        try:
            code, lines = check(ROOT, run_ids=True)
        finally:
            cli.PYTHON = was
        self.assertEqual(code, 0, "\n".join(lines))
        self.assertTrue(any("not attempted" in line and "command id(s) were not resolved" in line
                            for line in lines), "\n".join(lines))
        self.assertTrue(any("git+https://github.com/phanindrasai27/basis" in line
                            for line in lines), "\n".join(lines))
        self.assertFalse(any("resolved, ran" in line for line in lines), "\n".join(lines))

    def test_a_claim_set_without_the_reader_is_named_not_read(self):
        # No second implementation of the family's reader: without it the set is not read, and
        # the summary says so and counts as incomplete rather than inventing a verdict.
        import sys
        from assay import proof as proof_mod
        absent = object()
        was = sys.modules.get("basis", absent)
        sys.modules["basis"] = None
        try:
            summary = proof_mod.state({"claims": [{"verdict": "supported"},
                                                  {"verdict": "refuted"}]})
        finally:
            if was is absent:
                del sys.modules["basis"]
            else:
                sys.modules["basis"] = was
        self.assertEqual(summary["exit"], 3)
        self.assertIn("not read", summary["state"])
        self.assertEqual(summary["counts"]["refuted"], 1)
        self.assertEqual(summary["claims"], 2)


if __name__ == "__main__":
    unittest.main()
