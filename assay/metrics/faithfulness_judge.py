"""faithfulness_judge: a model reads the answer against its sources and says whether it holds.

This is the first metric here whose verdict is not decidable from the case. Ask two judges the same
question and you get two answers, which is why every complaint about eval frameworks is about a
number that moved without the code changing. It cannot be proved by breaking a rule. It is proved by
agreement, on a labelled set it did not write, with a bar fixed before the run and a kappa next to
the number so a favourable set cannot flatter it.

The judge is not part of this module. It is passed in, or taken from the environment, and when there
is none the proof reports the claim as unproven rather than as a number. That is the difference the
README insists on: a deterministic metric here is **proved**, and this one is **measured** or
**not measured**, and the two never look the same in the output.
"""
from __future__ import annotations

from .. import judges
from ..cases import Case
from .support import Finding, Result

NAME = "faithfulness_judge"
KIND = "judge"
LABEL = "case(s) the judge accepted"

DEFINITION = (
    "A judge is given the question, the sources and the answer, and says whether every factual "
    "claim in the answer is supported by the sources. The metric's verdict is the judge's verdict; "
    "it is proved by how often that verdict is the one a human wrote, not by construction."
)

PROOF = {
    "command": "assay.proof-faithfulness-judge",
    "claim_set": "claims/proof-faithfulness-judge.json",
    "threshold": 1.0,
    #: 300 RAGTruth responses with the annotators' labels, sampled once and committed, so the
    #: agreement number can be re-run by anyone who has a judge
    "labelled": "external/labelled/ragtruth-300.jsonl",
    #: fixed before any run: below this, the metric is refuted rather than reported
    "agreement_bar": {"agreement": 0.85, "kappa": 0.6},
}

CANNOT_SEE = [
    "whether the judge is stable across runs: the agreement number is one run, and a second run "
    "on the same cases is the measurement that would show it",
    "a labelled set it did not write is the only thing that makes the number mean anything, and "
    "one corpus is one corpus",
    "the judge's own reasoning is reported and not checked: a verdict with a wrong reason is a "
    "right verdict as far as this metric is concerned",
    "a claim the judge reads as supported because the source is silent, which is the failure a "
    "second judge would have to disagree with it about",
    "anything about cost or latency, which is why a judge metric sits behind the deterministic "
    "ones rather than in front of them",
]


def score(case: Case, threshold: float = 1.0, judge=None) -> Result:
    result = Result(case_id=case.id)
    judge = judge or case.extra.get("judge") or judges.from_env()
    if judge is None:
        raise judges.NotConfigured(
            "faithfulness_judge needs a judge: set ASSAY_JUDGE_BASE_URL, ASSAY_JUDGE_MODEL and "
            "ASSAY_JUDGE_KEY_FILE (or ASSAY_JUDGE_KEY), or pass one in")
    sources = [s.text for s in case.sources]
    verdict, reason = judge.verdict(case.question, case.answer, sources, case_id=case.id)
    result.findings.append(Finding(
        " ".join(case.answer.split())[:80], "judge", bool(verdict), "judge", "", "",
        " ".join(str(reason).split())[:200]))
    result.score = 1.0 if verdict else 0.0
    result.verdict = "pass" if result.score >= threshold else "fail"
    return result
