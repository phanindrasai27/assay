"""Measure the judge, one bounded chunk at a time, against a rate-limited provider.

The proof makes 300 calls on 300 committed labels. A free tier that allows 100 requests a day
cannot do that in one process, and a detached job dies when the run that started it ends. So the
run is chunked: each invocation makes as many calls as its time budget allows, appends each verdict
to a cache keyed by case id, prints the cumulative count, and exits. The next invocation resumes.

    export ASSAY_JUDGE_BASE_URL=https://api.groq.com/openai/v1
    export ASSAY_JUDGE_MODEL=openai/gpt-oss-20b
    export ASSAY_JUDGE_KEY_FILE=/path/to/key
    python3 scripts/judge-run.py --cache /tmp/judge-verdicts.jsonl --seconds 90

When the cache holds all 300, `--prove` runs the metric's own proof over the cache instead of over
the network, which is the same code path the tests use, and prints the agreement, the kappa, both
intervals, the constant-judge control and the verdict against the bar fixed in the metric's PROOF.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from assay import cases as cases_mod  # noqa: E402
from assay import judges  # noqa: E402

LABELLED = ROOT / "external" / "labelled" / "ragtruth-300.jsonl"


def cached(path: Path) -> dict:
    out = {}
    if path.is_file():
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                row = json.loads(line)
                out[str(row["id"])] = row
    return out


def run_chunk(cache: Path, seconds: float, workers: int) -> int:
    have = cached(cache)
    judge = judges.from_env()
    if judge is None:
        raise SystemExit("no judge configured: ASSAY_JUDGE_BASE_URL, ASSAY_JUDGE_MODEL and "
                         "ASSAY_JUDGE_KEY_FILE (or ASSAY_JUDGE_KEY)")
    todo = [c for c in cases_mod.load(LABELLED) if str(c.id) not in have]
    print("cached %d of %d, %d to do" % (len(have), len(have) + len(todo), len(todo)))
    start = time.time()
    added = 0
    with cache.open("a", encoding="utf-8") as fh, ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {}
        for case in todo:
            if time.time() - start > seconds:
                break
            futures[pool.submit(judge.verdict, case.question, case.answer,
                                [s.text for s in case.sources], case.id)] = case.id
        for future in as_completed(futures):
            try:
                verdict, reason = future.result()
            except Exception as exc:  # a rate limit is not a verdict
                print("a call did not answer: %s" % exc)
                continue
            fh.write(json.dumps({"id": str(futures[future]), "verdict": bool(verdict),
                                 "reason": str(reason)[:400]}) + "\n")
            fh.flush()
            added += 1
    total = len(cached(cache))
    rate = added / max(time.time() - start, 0.001)
    print("added %d in %.0fs (%.1f/s), cache now %d of %d"
          % (added, time.time() - start, rate, total, len(cases_mod.load(LABELLED))))
    return total


def prove(cache: Path) -> int:
    """Run the metric's proof over the cache, by handing the module a recorded judge."""
    from assay import metrics as metrics_mod
    from assay import proof as proof_mod
    from assay.metrics import faithfulness_judge

    faithfulness_judge.judge = judges.RecordedJudge(cache)
    p = proof_mod.run("faithfulness_judge", ROOT, faithfulness_judge)
    n = p.numbers
    print("labelled %s, judged %s" % (n.get("labelled"), n.get("judged")))
    if n.get("judged"):
        print("agreement %.3f [%.3f, %.3f]  kappa %.3f [%.3f, %.3f]  control kappa %.3f"
              % (n["agreement"], n["po_lo"], n["po_hi"], n["kappa"], n["kappa_lo"],
                 n["kappa_hi"], n["constant_kappa"]))
    for claim in p.claims:
        print("%-9s %-34s %s" % (claim["verdict"], claim["id"], claim["claim"][:110]))
    return 0 if all(c["verdict"] == "supported" for c in p.claims) else 3


def main(argv) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cache", default="/tmp/judge-verdicts.jsonl")
    ap.add_argument("--seconds", type=float, default=90.0)
    ap.add_argument("--workers", type=int, default=3)
    ap.add_argument("--prove", action="store_true", help="score the cache instead of calling out")
    args = ap.parse_args(argv)
    cache = Path(args.cache)
    if args.prove:
        return prove(cache)
    run_chunk(cache, args.seconds, args.workers)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
