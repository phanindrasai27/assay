"""cases: the unit an eval is made of, and the file it is kept in.

One case is one answer, the sources it was given, and - in the two sets that make a proof - what
the answer is known to be. A case is a JSON object on one line:

    {"id": "refund-1", "question": "...", "answer": "... [1]",
     "sources": [{"id": "1", "text": "..."}]}

The proof sets carry two more fields, and the metric never reads them: ``expect_unsupported``
names the specific the case was built to break, and ``defect`` names the way it is wrong. They
are here so the proof can check that a metric failed for the reason the case was made, not for
some other reason it happened to have.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class Source:
    id: str
    text: str


@dataclass
class Case:
    id: str
    question: str
    answer: str
    sources: list = field(default_factory=list)
    note: str = ""
    defect: str = ""
    expect_unsupported: str = ""
    declared: str = ""
    #: everything else the case carries: a schema, a tool declaration, an answerable flag. A
    #: metric reads what it needs from here, so a case file can serve more than one metric.
    extra: dict = field(default_factory=dict)

    def source(self, ident: str):
        for s in self.sources:
            if s.id == ident:
                return s
        return None


def load(path) -> list:
    """Read a JSONL case file. A line that is not a case is refused, not skipped."""
    path = Path(path)
    cases = []
    seen = set()
    for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        try:
            raw = json.loads(line)
        except json.JSONDecodeError as exc:
            raise ValueError(f"{path}:{n}: not JSON ({exc})") from exc
        if not raw.get("id"):
            raise ValueError(f"{path}:{n}: a case with no id")
        if raw["id"] in seen:
            raise ValueError(f"{path}:{n}: duplicate case id {raw['id']!r}")
        seen.add(raw["id"])
        sources = [Source(str(s.get("id", i + 1)), s.get("text", ""))
                   for i, s in enumerate(raw.get("sources") or [])]
        known = {"id", "question", "answer", "sources", "note", "defect",
                 "expect_unsupported", "declared"}
        cases.append(Case(
            id=raw["id"],
            question=raw.get("question", ""),
            answer=raw.get("answer", ""),
            sources=sources,
            note=raw.get("note", ""),
            defect=raw.get("defect", ""),
            expect_unsupported=raw.get("expect_unsupported", ""),
            declared=raw.get("declared", ""),
            extra={k: v for k, v in raw.items() if k not in known},
        ))
    return cases
