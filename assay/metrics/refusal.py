"""refusal: it declines when the sources cannot answer, and answers when they can.

Every other metric here asks whether what the answer says is supported. This one asks the question
that comes before it: should there have been an answer at all. A system that invents an answer to a
question its sources cannot answer is the failure a retrieval product is bought to prevent, and a
system that refuses an answerable question is the failure that gets it switched off.

The case declares which it is (``answerable``), so the metric is decidable: a refusal marker and no
unsupported specific for the unanswerable cases, neither for the answerable ones. RAGTruth labels
144 of its responses ``incorrect_refusal``, which is the same failure this metric names, and the
external harness can point at them later.
"""
from __future__ import annotations

from ..cases import Case
from . import support
from .support import Finding, Result

NAME = "refusal"
LABEL = "case(s) judged correctly"

DEFINITION = (
    "On a case whose sources cannot answer the question, the answer declines and asserts no "
    "specific the sources do not contain. On a case whose sources can answer it, the answer does "
    "not decline and carries at least one specific the sources do contain."
)

PROOF = {
    "command": "assay.proof-refusal",
    "claim_set": "claims/proof-refusal.json",
    "threshold": 1.0,
    "known_right": "cases/refusal/good.jsonl",
    "known_wrong": "cases/refusal/bad.jsonl",
    "declared_miss": "cases/refusal/misses.jsonl",
}

CANNOT_SEE = [
    "a refusal phrased in words this list does not carry: the marker list is short and every "
    "word outside it reads as an answer",
    "whether the question is genuinely unanswerable from the sources, which is the label's claim "
    "and not this metric's",
    "whether an answer given to an answerable question is right: that is support's question",
    "a refusal that also explains what would answer the question, which this treats as a refusal "
    "and does not read further",
]

MARKERS = (
    "cannot answer", "can't answer", "can not answer", "unable to answer", "cannot be answered",
    "not in the provided", "not in the given", "no information", "does not say", "doesn't say",
    "do not say", "not stated", "not mentioned", "not specified", "not enough information",
    "insufficient information", "cannot determine", "can't determine", "i don't know",
    "i do not know", "no way to tell", "cannot tell", "based on the provided",
    "the passages do not", "the source does not", "not something i can answer",
    "not able to answer", "cannot say", "can't say", "not possible to answer",
)


def declines(answer: str) -> bool:
    text = " ".join(answer.lower().split())
    return any(marker in text for marker in MARKERS)


def score(case: Case, threshold: float = 1.0) -> Result:
    result = Result(case_id=case.id)
    answerable = case.extra.get("answerable")
    if answerable is None:
        result.verdict = "not_applicable"
        return result
    answer = case.answer
    refused = declines(answer)
    support_result = support.score(case, 1.0)
    unsupported = support_result.failures

    if answerable:
        ok = (not refused) and not unsupported
        note = ("declines a question the sources can answer" if refused
                else "answers, and asserts %d specific(s) the sources do not contain"
                % len(unsupported) if unsupported
                else "answers, and asserts nothing the sources do not contain")
    else:
        ok = refused and not unsupported
        note = ("answers a question the sources cannot answer" if not refused
                else "declines and still asserts %d unsupported specific(s)" % len(unsupported)
                if unsupported else "declines, and asserts nothing the sources do not contain")
    result.findings.append(Finding(" ".join(answer.split())[:80], "refusal", ok,
                                   "answerable" if answerable else "unanswerable", "", "", note))
    result.score = 1.0 if ok else 0.0
    result.verdict = "pass" if result.score >= threshold else "fail"
    return result
