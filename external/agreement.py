"""Agreement between a metric's verdict and RAGTruth's human labels, per case.

The external measurement in ``ragtruth.py`` looks at one specific at a time, which is where the
metric's claim lives. This looks at the unit a pipeline actually uses: the case. A response is
labelled by the annotators, the metric gives it a verdict, and the question is how often the two
agree and how much of that agreement is chance.

Two label definitions are reported, because the answer depends on which one a reader means:

  strict       faithful only if the annotators marked no span at all
  substantive  faithful if the annotators marked no span they called a real hallucination,
               which drops the spans they marked implicit_true (correct, but not stated by the
               source: this metric will flag those, and it is right to by its own definition)

    python3 external/agreement.py --data /path/to/ragtruth [--split test] [--json out.json]
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from assay import agreement as A            # noqa: E402
from assay import metrics as metrics_mod    # noqa: E402
from assay.cases import Case, Source        # noqa: E402

from ragtruth import flatten                # noqa: E402


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True)
    ap.add_argument("--metric", default="support")
    ap.add_argument("--split", default="test", choices=["test", "train", "all"])
    ap.add_argument("--quality", default="good")
    ap.add_argument("--threshold", type=float, default=None)
    ap.add_argument("--json", default=None)
    args = ap.parse_args(argv)

    data = Path(args.data)
    sources = {json.loads(line)["source_id"]: json.loads(line)
               for line in (data / "source_info.jsonl").read_text(encoding="utf-8").splitlines()}
    responses = [json.loads(line)
                 for line in (data / "response.jsonl").read_text(encoding="utf-8").splitlines()]

    module = metrics_mod.discover()[args.metric]
    threshold = args.threshold if args.threshold is not None else module.PROOF["threshold"]

    verdicts, strict, substantive = [], [], []
    skipped = 0
    for row in responses:
        if args.split != "all" and row["split"] != args.split:
            continue
        if args.quality and row.get("quality") != args.quality:
            continue
        source = sources.get(row["source_id"])
        if not source:
            continue
        case = Case(id=str(row["id"]), question=source.get("prompt", "")[:200],
                    answer=row["response"],
                    sources=[Source("1", flatten(source["source_info"]))])
        result = module.score(case, threshold)
        if result.verdict == "not_applicable":
            skipped += 1
            continue
        verdicts.append(result.verdict == "pass")
        labels = row["labels"]
        strict.append(not labels)
        substantive.append(not any(not l.get("implicit_true") for l in labels))

    report = {
        "metric": args.metric, "split": args.split, "quality": args.quality,
        "threshold": threshold, "skipped_not_applicable": skipped,
        "strict": A.measure(verdicts, strict).as_dict(),
        "substantive": A.measure(verdicts, substantive).as_dict(),
    }
    if args.json:
        Path(args.json).write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8")

    print("%s against RAGTruth labels, split=%s, %d cases (%d not applicable), threshold %g\n"
          % (args.metric, args.split, len(verdicts), skipped, threshold))
    for name in ("strict", "substantive"):
        a = report[name]
        print("  %-12s agreement %.3f [%.3f, %.3f]   kappa %.3f [%.3f, %.3f]   "
              "metric-only %d, label-only %d" % (
                  name, a["po"], a["po_lo"], a["po_hi"], a["kappa"], a["kappa_lo"],
                  a["kappa_hi"], a["metric_only"], a["label_only"]))
    print("\n  a kappa near zero means the verdict and the label agree about as often as chance "
          "would on this set,\n  however high the agreement looks")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
