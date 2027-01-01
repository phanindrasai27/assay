"""citation: does every sentence that carries a checkable specific say which source it came from?

This is the metric next to ``support``, and it asks the other half of the same question. Support
asks *is the specific in the source*; citation asks *did the answer name the source at all*. An
answer can pass one and fail the other, which is why they are two metrics and not one score:

    "Refunds over $500 need sign-off [1]."    the source says $500   -> support pass, citation pass
    "Refunds over $500 need sign-off."        the source says $500   -> support pass, citation FAIL
    "Refunds over $900 need sign-off [1]."    the source says $500   -> support FAIL, citation pass

It is also the cheapest possible second metric: it needs the sentence splitter and the citation
resolver that ``assay.attribution`` already holds, so what it adds is a definition, three case
sets and a PROOF dict. Whether that is what a second metric costs in general is the question the
package's claim set names as not attempted.
"""
from __future__ import annotations

from .. import attribution as A
from .. import specifics as S
from ..cases import Case
from .support import Finding, Result

NAME = "citation"

LABEL = "sentence(s) attributed"

DEFINITION = (
    "Every sentence in an answer that carries a number, date, quoted span, name or identifier "
    "also carries a citation marker that resolves to a source the answer was given; the score "
    "is attributed sentences over sentences with something to attribute."
)

PROOF = {
    "command": "assay.proof-citation",
    "claim_set": "claims/proof-citation.json",
    "threshold": 1.0,
    "known_right": "cases/citation/good.jsonl",
    "known_wrong": "cases/citation/bad.jsonl",
    "declared_miss": "cases/citation/misses.jsonl",
}

CANNOT_SEE = [
    "whether the source a sentence cites contains the specific: that is the support metric's "
    "question, and an answer can cite the wrong source and pass here",
    "whether the source exists outside the answer's own source list, which is the only list this "
    "metric is given",
    "a sentence with no checkable specific: a wrong claim made only of ordinary words has "
    "nothing to attribute and is not counted",
    "whether a citation marker points at the part of the source that supports the sentence, as "
    "opposed to the right document",
]


def score(case: Case, threshold: float = 1.0) -> Result:
    result = Result(case_id=case.id)
    for start, end, sentence in A.sentences(case.answer):
        specs = [s for s in S.specifics(sentence)]
        if not specs:
            continue
        found = A.cited(sentence, case.sources)
        missing = A.unresolved(sentence, case.sources)
        text = " ".join(sentence.split())
        if found:
            result.findings.append(Finding(
                text, "sentence", True, "cited " + ",".join(s.id for s in found), found[0].id,
                "", "carries %d specific(s)" % len(specs)))
        elif missing:
            result.findings.append(Finding(
                text, "sentence", False, "unresolved", "",
                "", "the marker [%s] points at no source the answer was given"
                % ", ".join(missing)))
        else:
            result.findings.append(Finding(
                text, "sentence", False, "uncited", "",
                "", "carries %d specific(s) and no citation" % len(specs)))
    if not result.findings:
        result.verdict = "not_applicable"
        return result
    result.score = result.supported / result.total
    result.verdict = "pass" if result.score >= threshold else "fail"
    return result
