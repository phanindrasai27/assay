"""assay's support metric against RAGTruth, measured at the level of one specific.

The proof inside the package has a weakness the package says out loud: the known-right set was
written by the same hand as the normaliser, so 0 false alarms on it is partly construction. The
only fix is answers and sources from another hand. RAGTruth is that: 17,790 responses generated
by six real models over retrieved sources, annotated by humans at the word level, with the source
text shipped beside each response (MIT, ParticleMedia/RAGTruth).

The unit here is one specific, not one response, because that is what the metric claims. For
every number, date, quoted span, name and identifier the extractor finds in a response:

  in a span the annotators called a hallucination   the metric should flag it
  in a span marked implicit_true                    correct, but the source does not state it,
                                                    so flagging it is right by the metric's own
                                                    definition and wrong by the label: counted
                                                    separately, never folded into either
  in no span at all                                 the metric should not flag it

and a hallucination span the metric cannot see, because it carries no specific, is counted too.
That last number is the declared blind spot with a size on it.

    python3 external/ragtruth.py --data /path/to/ragtruth [--split test] [--json out.json]
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from assay import cases as cases_mod          # noqa: E402
from assay.cases import Case, Source          # noqa: E402
from assay import metrics as metrics_mod      # noqa: E402

TASKS = ("Summary", "QA", "Data2txt")


def flatten(info) -> str:
    """The retrieval context as text: the passages for QA, the record for data-to-text."""
    if isinstance(info, str):
        return info
    if isinstance(info, dict):
        parts = []
        for key, value in info.items():
            if isinstance(value, str):
                parts.append(value)
            elif isinstance(value, dict):
                parts.append("\n".join("%s: %s" % (k, v) for k, v in value.items() if v is not None))
            elif isinstance(value, list):
                parts.append("\n".join(str(v) for v in value))
            elif value is not None:
                parts.append(str(value))
        return "\n".join(parts)
    return str(info)


def overlaps(start: int, end: int, label) -> bool:
    return start < label["end"] and label["start"] < end


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True, help="directory holding response.jsonl and source_info.jsonl")
    ap.add_argument("--split", default="test", choices=["test", "train", "all"])
    ap.add_argument("--quality", default="good", help="keep only responses with this quality field")
    ap.add_argument("--json", default=None)
    ap.add_argument("--limit", type=int, default=None)
    args = ap.parse_args(argv)

    data = Path(args.data)
    sources = {}
    for line in (data / "source_info.jsonl").read_text(encoding="utf-8").splitlines():
        row = json.loads(line)
        sources[row["source_id"]] = row
    responses = [json.loads(line) for line in
                 (data / "response.jsonl").read_text(encoding="utf-8").splitlines()]

    metric = metrics_mod.discover()["support"]

    rows = []
    for row in responses:
        if args.split != "all" and row["split"] != args.split:
            continue
        if args.quality and row.get("quality") != args.quality:
            continue
        source = sources.get(row["source_id"])
        if not source:
            continue
        rows.append((row, source))
    if args.limit:
        rows = rows[:args.limit]

    started = time.time()
    by_task = defaultdict(Counter)
    examples = defaultdict(list)
    classes = Counter()
    hay_cache = {}

    for row, source in rows:
        task = source["task_type"]
        case = Case(id=str(row["id"]), question=source.get("prompt", "")[:200],
                    answer=row["response"],
                    sources=[Source("1", flatten(source["source_info"]))])
        result = metric.score(case, 1.0)
        labels = row["labels"]
        counters = by_task[task]
        counters["responses"] += 1
        if labels:
            counters["responses_with_a_label"] += 1
        flagged_any = False
        seen_span = set()
        spans = [(sp.start, sp.end) for sp in specifics_for(case)]
        source_key = row["source_id"]
        if source_key not in hay_cache:
            from assay import specifics as S
            hay_cache[source_key] = {t.canon for t in S.tokens(case.sources[0].text)}
        hay = hay_cache[source_key]
        for index, finding in enumerate(result.findings):
            spec = spans[index] if index < len(spans) else (0, 0)
            counters["specifics"] += 1
            hits = [l for l in labels if overlaps(spec[0], spec[1], l)]
            real = [l for l in hits if not l.get("implicit_true")]
            implicit = [l for l in hits if l.get("implicit_true")]
            if finding.supported:
                if real:
                    counters["missed"] += 1
                    _example(examples, "missed", row, source, finding, real)
                else:
                    counters["clean"] += 1
            else:
                flagged_any = True
                if real:
                    counters["caught"] += 1
                elif implicit:
                    counters["flagged_implicit_true"] += 1
                    _example(examples, "implicit_true", row, source, finding, implicit)
                else:
                    counters["false_alarms"] += 1
                    # is this specific absent from the source entirely, or present in pieces?
                    spec_tokens = [sp.canon for sp in specifics_for(case)
                                   if sp.text == finding.text]
                    tokens = spec_tokens[0] if spec_tokens else ()
                    present = sum(1 for tok in tokens if tok in hay)
                    where = ("all" if present == len(tokens) else
                             ("some" if present else "none"))
                    classes["%s:%s" % (finding.kind, where)] += 1
                    _example(examples, "false_alarm", row, source, finding, [])
        if flagged_any:
            counters["responses_flagged"] += 1
        # hallucination spans this metric has nothing to say about: no specific inside
        for label in labels:
            key = (label["start"], label["end"], label["text"][:40])
            if key in seen_span:
                continue
            seen_span.add(key)
            if not any(overlaps(label["start"], label["end"], {"start": a, "end": b})
                       for a, b in spans):
                counters["spans_with_no_specific"] += 1

    elapsed = time.time() - started
    report = {"split": args.split, "quality": args.quality, "responses": len(rows),
              "corpus_responses": len(responses), "corpus_sources": len(sources),
              "seconds": round(elapsed, 1), "by_task": {k: dict(v) for k, v in by_task.items()},
              "false_alarm_classes": dict(classes.most_common()),
              "examples": {k: v[:5] for k, v in examples.items()}}

    total = Counter()
    for task in by_task:
        total.update(by_task[task])
    report["all"] = dict(total)

    if args.json:
        Path(args.json).write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8")

    print("assay support against RAGTruth  split=%s quality=%s  %d responses  %.1fs\n"
          % (args.split, args.quality, len(rows), elapsed))
    header = ("task", "resp", "spec", "in halluc", "caught", "missed", "false al",
              "implicit", "spans unseen")
    print("  %-9s %6s %7s %8s %7s %7s %9s %9s %12s" % header)
    for task in TASKS:
        if task not in by_task:
            continue
        c = by_task[task]
        print("  %-9s %6d %7d %8d %7d %7d %9d %9d %12d" % (
            task, c["responses"], c["specifics"], c["caught"] + c["missed"], c["caught"],
            c["missed"], c["false_alarms"], c["flagged_implicit_true"],
            c["spans_with_no_specific"]))
    c = total
    print("  %-9s %6d %7d %8d %7d %7d %9d %9d %12d" % (
        "all", c["responses"], c["specifics"], c["caught"] + c["missed"], c["caught"],
        c["missed"], c["false_alarms"], c["flagged_implicit_true"], c["spans_with_no_specific"]))

    in_scope = c["caught"] + c["missed"]
    if in_scope:
        print("\n  recall on hallucinated specifics   %d/%d (%.1f%%)"
              % (c["caught"], in_scope, 100.0 * c["caught"] / in_scope))
    clean = c["clean"] + c["false_alarms"]
    if clean:
        print("  false alarms on clean specifics    %d/%d (%.1f%%)"
              % (c["false_alarms"], clean, 100.0 * c["false_alarms"] / clean))
    if c["flagged_implicit_true"]:
        print("  correct but not in the source      %d specifics flagged, which is the metric "
              "being right by its own definition and wrong by the label"
              % c["flagged_implicit_true"])
    print("  hallucination spans with no specific to check   %d" % c["spans_with_no_specific"])
    return 0


def specifics_for(case):
    """The specifics of a case, in the order the metric found them, with their spans."""
    from assay import specifics as S
    return S.specifics(case.answer)


def _example(store, kind, row, source, finding, labels):
    if len(store[kind]) >= 5:
        return
    store[kind].append({"response_id": row["id"], "model": row["model"],
                        "task": source["task_type"], "specific": finding.text,
                        "kind": finding.kind, "note": finding.note,
                        "labels": [l.get("label_type") for l in labels]})


if __name__ == "__main__":
    raise SystemExit(main())
