"""pipeline: retrieval, generation, answer, scored by every metric in one command.

A metric library is not what a team needs. What it needs is the same thing pointed at its own system:
give the tool a corpus and a set of questions, and it retrieves, answers, scores every answer with
every metric that applies, and runs every metric's proof in the same invocation. That is the
difference between a bag of checks and something you can wire into a release.

Two generators, and the difference is honest:

* ``extractive`` (default) answers by quoting the passage it retrieved. It needs no key, it is
  deterministic, and it is a poor writer: the point of it is that the whole path from corpus to
  score runs anywhere, including CI.
* ``recorded`` reads answers from a file, which is how you score the system you actually have. The
  answers are whatever your pipeline produced; this module does not care.

Retrieval is BM25 over the corpus, written out rather than imported, because a dependency here would
be one more thing between a reader and the number.
"""
from __future__ import annotations

import json
import math
import re
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from . import cases as cases_mod
from . import metrics as metrics_mod
from .cases import Case, Source

K1, B = 1.5, 0.75
TOKEN = re.compile(r"[a-z0-9]+")


def tokens(text: str) -> list:
    return TOKEN.findall(text.lower())


@dataclass
class Document:
    id: str
    title: str
    text: str
    tokens: list = field(default_factory=list)
    length: int = 0


class BM25:
    """Retrieval, in thirty lines, so the pipeline has no dependency and no surprise."""

    def __init__(self, documents):
        self.documents = documents
        for doc in documents:
            doc.tokens = tokens(doc.title + " " + doc.text)
            doc.length = len(doc.tokens)
        self.average = (sum(d.length for d in documents) / len(documents)) if documents else 0.0
        self.frequency = Counter()
        for doc in documents:
            self.frequency.update(set(doc.tokens))
        self.total = len(documents)

    def idf(self, term):
        seen = self.frequency.get(term, 0)
        return math.log(1 + (self.total - seen + 0.5) / (seen + 0.5))

    def search(self, question, k=3):
        terms = tokens(question)
        scored = []
        for doc in self.documents:
            counts = Counter(doc.tokens)
            score = 0.0
            for term in terms:
                if term not in counts:
                    continue
                tf = counts[term]
                score += self.idf(term) * (tf * (K1 + 1)) / (
                    tf + K1 * (1 - B + B * doc.length / (self.average or 1)))
            if score:
                scored.append((score, doc))
        scored.sort(key=lambda pair: (-pair[0], pair[1].id))
        return scored[:k]


def load_corpus(path) -> list:
    docs = []
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        if line.strip():
            row = json.loads(line)
            docs.append(Document(str(row["id"]), row.get("title", ""), row.get("text", "")))
    return docs


def load_questions(path) -> list:
    return [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines()
            if line.strip()]


def load_answers(path) -> dict:
    return {str(json.loads(line)["id"]): json.loads(line)["answer"]
            for line in Path(path).read_text(encoding="utf-8").splitlines() if line.strip()}


def extractive(question, hits, minimum=0.5) -> str:
    """Quote the passage that was retrieved, or decline when nothing scored."""
    if not hits or hits[0][0] < minimum:
        return "I can't answer that from the provided sources."
    best = hits[0][1]
    sentence = re.split(r"(?<=[.!?])\s+", best.text.strip())[0].rstrip(".")
    # the marker goes before the full stop, because a citation after the sentence ends is a
    # citation of nothing: that is the first thing this pipeline taught its own author
    return "%s [1]." % sentence


def run(corpus_path, questions_path, answers_path=None, k=3, generator="extractive"):
    """Retrieve, answer, score. Returns one row per question with every metric's verdict."""
    documents = load_corpus(corpus_path)
    questions = load_questions(questions_path)
    recorded = load_answers(answers_path) if answers_path else {}
    retriever = BM25(documents)
    metrics = metrics_mod.discover()
    # a metric that needs a declaration the question does not carry has nothing to say here
    applicable = [name for name in sorted(metrics)
                  if name not in ("schema", "tools", "faithfulness_judge")]
    rows = []
    for row in questions:
        qid = str(row["id"])
        hits = retriever.search(row["question"], k)
        if qid in recorded:
            answer = recorded[qid]
            used = "recorded"
        else:
            answer = extractive(row["question"], hits)
            used = generator
        case = Case(id=qid, question=row["question"], answer=answer,
                    sources=[Source(str(i + 1), doc.text) for i, (_, doc) in enumerate(hits)],
                    extra={"answerable": row.get("answerable", True)})
        scored = {}
        for name in applicable:
            result = metrics[name].score(case, metrics[name].PROOF["threshold"])
            scored[name] = {"verdict": result.verdict,
                            "score": None if result.score is None else round(result.score, 3),
                            "failed": [f.text for f in result.failures]}
        rows.append({"id": qid, "question": row["question"], "answer": answer,
                     "retrieved": [doc.id for _, doc in hits], "generator": used,
                     "metrics": scored})
    return {"questions": len(rows), "corpus": len(documents), "k": k, "rows": rows,
            "metrics": applicable}


def summarise(report) -> tuple:
    """(lines, exit code): 1 if a metric failed an answer, 0 if every metric passed everywhere."""
    lines = []
    failed = 0
    unscored = 0
    names = report["metrics"]
    lines.append("  %-8s %s" % ("question", "  ".join("%-9s" % n[:9] for n in names)))
    for row in report["rows"]:
        cells = []
        for name in names:
            entry = row["metrics"][name]
            if entry["verdict"] == "not_applicable":
                cells.append("%-9s" % "-")
                unscored += 1
            else:
                cells.append("%-9s" % entry["verdict"].upper() if entry["verdict"] == "fail"
                             else "%-9s" % entry["verdict"])
                if entry["verdict"] == "fail":
                    failed += 1
        lines.append("  %-8s %s" % (row["id"], "  ".join(cells)))
    lines.append("")
    lines.append("  %d questions, %d documents, %d metric verdicts, %d failed, %d not applicable"
                 % (report["questions"], report["corpus"], report["questions"] * len(names),
                    failed, unscored))
    for row in report["rows"]:
        for name, entry in row["metrics"].items():
            if entry["verdict"] == "fail":
                lines.append("    %s  %s  %s" % (row["id"], name, ", ".join(entry["failed"])[:90]))
    return lines, (1 if failed else 0)
