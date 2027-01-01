"""Two rules about the command registry, checked the way the family checks them.

The family's rule, as of `basis/family.py:orphan_declarations`: a declared command id has to be
named by a grid cell or by a claim in a published set, or it is an orphan and the family goes
incomplete. The grid is basis's; the claims are this repository's, so the rule can be run here,
on the registry this repository actually ships.

The second rule is the one the first one creates. `assay check` resolves and runs every id a claim
names, so a claim that names `assay.check` makes the checker call itself. The declared id therefore
runs with `--no-run-ids`; the build runs the full check, and the claim's own text says what the
exit code does and does not mean.
"""
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
COMMANDS = ROOT / "claims" / "commands.json"
BASIS = ROOT / "claims" / "basis.json"


def registry():
    return json.loads(COMMANDS.read_text(encoding="utf-8"))


def published_claims():
    return json.loads(BASIS.read_text(encoding="utf-8"))["claims"]


class DeclarationTest(unittest.TestCase):

    def test_every_declared_id_is_named_by_a_claim(self):
        doc = registry()
        declared = {"%s.%s" % (doc["tool"], key) for key in doc["commands"]}
        named = {c.get("command") for c in published_claims() if c.get("command")}
        self.assertEqual(
            sorted(declared - named), [],
            "a declared command id that no claim names is an orphan: the family prints it and "
            "goes incomplete, and nothing in this repository runs it either")

    def test_the_checker_does_not_call_itself(self):
        argv = registry()["commands"]["check"]["argv"]
        self.assertIn(
            "--no-run-ids", argv,
            "assay.check is named by a claim and the checker runs every id a claim names; "
            "without --no-run-ids the claim calls the checker, which calls it again")

    def test_the_check_claim_is_about_the_exit_code(self):
        claim = [c for c in published_claims() if c.get("command") == "assay.check"]
        self.assertEqual(len(claim), 1, "exactly one claim should name assay.check")
        claim = claim[0]
        self.assertEqual(claim["verdict"], "supported")
        self.assertEqual(claim["mode"], "gate")
        self.assertEqual(claim["coverage"]["n"], claim["coverage"]["of"])
        self.assertTrue(claim["falsifier"], "a claim with no falsifier cannot be refuted")
        self.assertTrue(claim["cannot_see"], "a claim that cannot see nothing is not a claim")


if __name__ == "__main__":
    unittest.main()
