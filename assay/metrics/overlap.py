"""overlap: how much of the answer's wording is in the retrieved context at all.

This is support's blunt cousin and it is here on purpose. Support asks whether each *specific* is
traceable; overlap asks the coarser question every retrieval product asks first, which is whether
the answer is even talking about the material it was given. It needs no normalisation, no citation
parsing and no notion of a claim, so it is cheap, and it is the one to run on every response in
production rather than on the ones someone remembered to label.

The definition is deliberately crude, because a crude metric that says so is worth more than a
clever one that hides its threshold: a sentence is **covered** when at least half of its content
words appear in the context. The score is covered over checkable, and a sentence with fewer than
three content words is not checkable.
"""
from __future__ import annotations

from .. import specifics as S
from ..cases import Case
from .support import Finding, Result

NAME = "overlap"
LABEL = "sentence(s) covered"

DEFINITION = (
    "A sentence in an answer is covered when at least half of its content words, which are its "
    "words that are not in the stop list, appear in the retrieved context. The score is covered "
    "sentences over sentences with at least three content words."
)

PROOF = {
    "command": "assay.proof-overlap",
    "claim_set": "claims/proof-overlap.json",
    "threshold": 0.8,
    "known_right": "cases/overlap/good.jsonl",
    "known_wrong": "cases/overlap/bad.jsonl",
    "declared_miss": "cases/overlap/misses.jsonl",
}

CANNOT_SEE = [
    "whether the words are used to say the same thing: a sentence whose words all appear in the "
    "context and means the opposite is covered",
    "a number, a date or a name that is wrong but whose words are in the context, which is "
    "support's question and not this one",
    "the order of the words, so a sentence stitched from two parts of the context is covered",
    "a sentence under three content words, which has too little in it to check",
    "whether the context itself is right, or whether the answer needed a source it was not given",
]

MIN_WORDS = 3
COVERED = 0.5


def content(text: str) -> list:
    """The words of a passage that carry meaning: not stop words, not punctuation."""
    words = []
    for tok in S.tokens(text):
        if tok.kind != "word":
            words.append(tok.canon)
            continue
        if tok.canon in S.STOP or len(tok.canon) < 3:
            continue
        words.append(tok.canon)
    return words


def score(case: Case, threshold: float = 1.0) -> Result:
    result = Result(case_id=case.id)
    context = set()
    for source in case.sources:
        context.update(content(source.text))
    if not context:
        result.verdict = "not_applicable"
        return result
    for start, end, sentence in _sentences(case.answer):
        words = content(sentence)
        if len(words) < MIN_WORDS:
            continue
        present = [w for w in words if w in context]
        share = len(present) / len(words)
        ok = share >= COVERED
        result.findings.append(Finding(
            " ".join(sentence.split()), "sentence", ok, "context", "", "",
            "%d of %d content words in the context (%.0f%%)" % (
                len(present), len(words), 100 * share)))
    if not result.findings:
        result.verdict = "not_applicable"
        return result
    result.score = result.supported / result.total
    result.verdict = "pass" if result.score >= threshold else "fail"
    return result


def _sentences(text: str):
    from .. import attribution as A
    return A.sentences(text)
