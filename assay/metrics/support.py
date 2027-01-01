"""support: is every specific in the answer traceable to the source it cites?

The definition, in one sentence, is the one the metric computes and nothing wider:

    An answer's **specifics** are its numbers, dates, quoted spans, names and identifiers.
    A specific is **traceable** when the source cited by its own sentence contains it, in the
    canonical form ``assay.specifics`` compares in. The score is traceable / checkable.

Two rules keep the number honest, and both come from the family's record:

* an answer with no checkable specifics has **no** score. It is ``not_applicable``, not 1.0,
  because a rate over nothing is not a pass (basis R1).
* a specific with no citation is checked against every source the answer was given, and counted
  as ``uncited``. It can pass, and the count is reported, because "traceable" and "cited" are
  two different claims and this metric makes only the first.

What it does not do is in ``cannot_see``, and the proof measures the blind spot rather than
describing it: ``cases/support/misses.jsonl`` holds answers that are wrong in ways this metric
says it cannot see, and the proof fails if the metric starts flagging them, because that would
mean the declared blind spot is out of date.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Optional

from .. import attribution as A
from .. import specifics as S
from ..cases import Case, Source

NAME = "support"

#: what one unit of the score is, for the CLI and for a reader of the score line
LABEL = "specific(s) traceable"

DEFINITION = (
    "Every number, date, quoted span, name and identifier in an answer is traceable to the "
    "source its sentence cites; the score is traceable over checkable, and an answer with "
    "nothing checkable has no score."
)

PROOF = {
    "command": "assay.proof-support",
    "claim_set": "claims/proof-support.json",
    "threshold": 1.0,
    "known_right": "cases/support/good.jsonl",
    "known_wrong": "cases/support/bad.jsonl",
    "declared_miss": "cases/support/misses.jsonl",
}

CANNOT_SEE = [
    "whether a sentence built only from traceable specifics is true, entailed by the source, or "
    "answers the question",
    "a contradiction or a negation: 'eligible' and 'not eligible' carry the same specifics",
    "a relation between two true numbers: swapping which of them is the limit keeps both "
    "traceable",
    "an omission: a caveat the source carries and the answer leaves out has no specific to check",
    "a date written 03/04/2026, which is two different days depending on the country",
    "a percentage written as a decimal (5% against 0.05), which is arithmetic this metric does "
    "not do",
    "a specific inside a table or an image, which is not text this metric reads",
    "a one-word name at the start of a sentence, where a capital letter is not evidence of a "
    "name and this metric does not treat it as one",
    "a number the source writes as a word: 'seven years' against '7 years', which the external "
    "measurement on RAGTruth found to be 773 of 2,251 false alarms",
    "an abbreviation the source uses instead of the word the answer wrote: 'CA' against "
    "'California', 'Sunday' against 'Sundays'",
    "a source that is a structured record rather than prose, where the answer paraphrases a "
    "field: data-to-text is 1,165 of the 2,251 false alarms the external run found",
]

SENT = re.compile(r"[^.!?\n]+[.!?]*")
CITE = re.compile(r"\[([^\]]{1,40})\]")


@dataclass
class Finding:
    text: str
    kind: str
    supported: bool
    scope: str
    source: str = ""
    excerpt: str = ""
    note: str = ""

    def as_dict(self):
        out = {"text": self.text, "kind": self.kind, "supported": self.supported,
               "scope": self.scope}
        if self.source:
            out["source"] = self.source
        if self.excerpt:
            out["excerpt"] = self.excerpt
        if self.note:
            out["note"] = self.note
        return out


@dataclass
class Result:
    case_id: str
    findings: list = field(default_factory=list)
    uncited: int = 0
    verdict: str = "not_applicable"
    score: Optional[float] = None

    @property
    def total(self):
        return len(self.findings)

    @property
    def supported(self):
        return sum(1 for f in self.findings if f.supported)

    @property
    def failures(self):
        return [f for f in self.findings if not f.supported]

    def as_dict(self):
        return {"case": self.case_id, "verdict": self.verdict, "score": self.score,
                "traceable": self.supported, "checkable": self.total, "uncited": self.uncited,
                "findings": [f.as_dict() for f in self.findings]}


def score(case: Case, threshold: float = 1.0) -> Result:
    """Score one case. Nothing is rounded: the answer either has every specific or it does not."""
    result = Result(case_id=case.id)
    cache = {}

    def haystack(source: Source):
        if source.id not in cache:
            cache[source.id] = S.tokens(source.text)
        return cache[source.id]

    for spec in S.specifics(case.answer):
        a, b = A.sentence_at(case.answer, spec.start)
        cited = A.cited(case.answer[a:b], case.sources)
        if cited:
            scope = "cited " + ",".join(s.id for s in cited)
            pool = cited
        else:
            scope = "all sources"
            pool = case.sources
            result.uncited += 1
        hit = None
        for source in pool:
            toks = haystack(source)
            at = S.contains(toks, spec.canon)
            if at is None and spec.fallback:
                at = S.contains(toks, spec.fallback)
                if at is not None:
                    hit = (source, toks, at, "number only: the source states no unit")
                    break
            if at is not None:
                hit = (source, toks, at, "")
                break
        if hit:
            source, toks, at, note = hit
            result.findings.append(Finding(
                spec.text, spec.kind, True, scope, source.id,
                S.excerpt(source.text, toks, at, len(spec.canon)), note))
        else:
            where = (", ".join(s.id for s in pool) if pool else "no source at all")
            result.findings.append(Finding(spec.text, spec.kind, False, scope, "",
                                           "", f"not in {where}"))

    if not result.findings:
        result.verdict = "not_applicable"
        return result
    result.score = result.supported / result.total
    result.verdict = "pass" if result.score >= threshold else "fail"
    return result
