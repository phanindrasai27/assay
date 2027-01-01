"""numeric: a figure that names the same thing twice is the same figure.

A number can be traceable to its source and still be wrong inside the document that carries it. A
report says the total is $1.2M on page one and $1.4M on page three; both numbers came from
somewhere, and the document is unusable. That failure needs no source to catch, only the document,
which makes it decidable and cheap.

The definition is narrow on purpose. A number is checked against another number only when they
share a **label**: up to three content words immediately before it, with stop words dropped. "the
refund limit is $500" and "the refund limit is $5,000" share the label "refund limit" and must
agree. A bare number, or one whose label is a pronoun, is not checked at all, and that is the
metric's declared blind spot rather than a gap someone finds later.
"""
from __future__ import annotations

import re

from .. import specifics as S
from ..cases import Case
from .support import Finding, Result

NAME = "numeric"
LABEL = "figure(s) consistent"

DEFINITION = (
    "Two numbers in one answer that share a label, which is the content words immediately before "
    "them, must have the same value in canonical form. The score is labels with one value over "
    "labels that name a number more than once."
)

PROOF = {
    "command": "assay.proof-numeric",
    "claim_set": "claims/proof-numeric.json",
    "threshold": 1.0,
    "known_right": "cases/numeric/good.jsonl",
    "known_wrong": "cases/numeric/bad.jsonl",
    "declared_miss": "cases/numeric/misses.jsonl",
}

CANNOT_SEE = [
    "a figure stated once, which has nothing to be inconsistent with",
    "a bare number, or one whose label is a pronoun: 'it was $1.2M, then $1.4M' is not checked",
    "two figures with different labels that are the same quantity in the world: 'the cap' and "
    "'the limit' are two labels here",
    "arithmetic: a document whose parts do not add up to its total is not checked",
    "a figure whose label is a year: 'the 2024 figure' and 'the 2025 figure' are two labels",
]

LABEL_WORDS = 3


def _label(answer: str, start: int) -> str:
    """The content words immediately before a number, which name what it is a number of."""
    before = answer[:start]
    words = []
    for tok in reversed(S.tokens(before)):
        if tok.kind != "word":
            break
        if tok.canon in S.STOP or len(tok.canon) < 2:
            if words:
                break
            continue
        words.append(tok.canon)
        if len(words) >= LABEL_WORDS:
            break
    return " ".join(reversed(words))


def score(case: Case, threshold: float = 1.0) -> Result:
    result = Result(case_id=case.id)
    groups = {}
    for spec in S.specifics(case.answer, unique=False):
        if spec.kind not in ("number", "date"):
            continue
        label = _label(case.answer, spec.start)
        if not label:
            continue
        groups.setdefault(label, []).append(spec)
    if not groups:
        result.verdict = "not_applicable"
        return result
    for label, specs in sorted(groups.items()):
        if len(specs) < 2:
            continue
        values = sorted({s.canon[0] for s in specs})
        bare = sorted({(s.fallback[0] if s.fallback else s.canon[0]) for s in specs})
        # A currency stated on one mention and not the other is not the figure disagreeing with
        # itself; a currency stated differently on both is.
        ok = len(values) == 1 or len(bare) == 1
        result.findings.append(Finding(
            label, "figure", ok, "label", "", "",
            "one value (%s)" % (values[0] if len(values) == 1 else bare[0]) if ok else
            "%d values for one label: %s" % (len(values), ", ".join(
                s.text for s in specs))))
    if not result.findings:
        # every label named a number once: nothing in this document can be inconsistent
        result.verdict = "not_applicable"
        return result
    result.score = result.supported / result.total
    result.verdict = "pass" if result.score >= threshold else "fail"
    return result
