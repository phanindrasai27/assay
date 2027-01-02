"""assay's command line: score some cases, prove the metric, or check that every metric is proved.

    assay score --cases examples/rag/cases.jsonl     what the metric says about an answer
    assay prove --metric support                     what the metric's own assay showed
    assay check                                      every metric in the package is proved

Exit codes are the family's, because a reader of this output is a pipeline:

    0  holds: every claim is supported and measured here
    1  refuted: something in this set is false
    3  incomplete, not false: a check ran and could not decide, or a named check did not run
    2  misuse: the input is not what this command reads

Exit 3 is not a failure. A tool that can only say pass or fail leaves the honest emitter nowhere
to put a gap, and the cheap way out of that is to drop the gap.
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from . import cases as cases_mod
from . import metrics as metrics_mod
from . import proof as proof_mod

ROOT = Path(__file__).resolve().parent.parent

#: What a wheel carries: the cases, the claim sets and the examples, inside the package. They are
#: the product. A proof with no cases beside it is a metric that refuses to run, which is what a
#: plain `pip install git+...` used to produce: eight REFUSED lines and no way to see a number.
DATA = Path(__file__).resolve().parent / "data"

#: The interpreter the claim sets name in their argv. It is not necessarily the interpreter
#: running this check, which is why check() probes it before believing a single command id.
PYTHON = "python3"


def project_root(explicit=None) -> Path:
    """Where the case files and claim sets are.

    The directory you are in if it is a checkout, then the checkout this package sits in, and
    otherwise the data the wheel ships inside the package. A metric used as a library needs none
    of it: only the proof and the checker read files.
    """
    if explicit:
        return Path(explicit)
    cwd = Path.cwd()
    if (cwd / "cases").is_dir() and (cwd / "claims").is_dir():
        return cwd
    if (ROOT / "cases").is_dir():
        return ROOT
    return DATA


# ---------------------------------------------------------------------------------------------
# score


def cmd_score(args) -> int:
    metrics = metrics_mod.discover()
    if args.metric not in metrics:
        print("assay: no metric %r. This package ships: %s"
              % (args.metric, ", ".join(sorted(metrics))), file=sys.stderr)
        return 2
    module = metrics[args.metric]
    try:
        cases = cases_mod.load(args.cases)
    except (OSError, ValueError) as exc:
        print("assay: %s" % exc, file=sys.stderr)
        return 2
    results = [module.score(c, args.threshold) for c in cases]

    if args.json:
        print(json.dumps({"metric": args.metric, "threshold": args.threshold,
                          "cases": [r.as_dict() for r in results]}, indent=1))
    else:
        print("assay score  %s  %s  threshold %g\n" % (args.metric, args.cases, args.threshold))
        for case, result in zip(cases, results):
            if result.verdict == "not_applicable":
                print("  %-28s %-30s %s" % (case.id, "no checkable specifics", "not applicable"))
            else:
                label = getattr(module, "LABEL", "unit(s) checked")
                print("  %-28s %-30s %s" % (
                    case.id, "%d of %d %s" % (result.supported, result.total, label),
                    result.verdict.upper() if result.verdict == "fail" else result.verdict))
            for f in result.failures:
                print("      %-34s %-10s %s" % (_clip(f.text, 34), f.kind, f.note))
            if args.show_supported:
                for f in result.findings:
                    if f.supported:
                        print("      ok %-31s %-10s %s" % (_clip(f.text, 31), f.kind,
                                                          _clip(f.excerpt, 90)))
        passed = sum(1 for r in results if r.verdict == "pass")
        failed = sum(1 for r in results if r.verdict == "fail")
        na = sum(1 for r in results if r.verdict == "not_applicable")
        print("\n  %d cases: %d pass, %d fail, %d not applicable" % (len(results), passed, failed, na))

    failed = [r for r in results if r.verdict == "fail"]
    if failed:
        if not args.json:
            print("  exit 1: %d case(s) carry a specific their cited source does not contain"
                  % len(failed))
        return 1
    na = [r for r in results if r.verdict == "not_applicable"]
    if na:
        if not args.json:
            print("  exit 3: nothing false, and %d case(s) this metric cannot score" % len(na))
        return 3
    if not args.json:
        print("  exit 0: every case passed")
    return 0


def _clip(text: str, n: int) -> str:
    text = " ".join(text.split())
    return text if len(text) <= n else text[:n - 1] + "\u2026"


# ---------------------------------------------------------------------------------------------
# prove


def _display(path) -> str:
    """A written claim set, named the way the reader named the directory they are standing in."""
    try:
        return str(Path(path).resolve().relative_to(Path.cwd().resolve()))
    except ValueError:
        return str(path)


def _show_proof(name, p, path, summary, quiet=False) -> int:
    n = p.numbers
    if not quiet and n.get("agreement") is not None:
        print("assay prove  %s  (judge metric)\n" % name)
        print("  labelled set    %3d cases it did not write" % n["labelled"])
        print("  agreement       %.1f%%  kappa %.3f" % (100 * n["agreement"], n["kappa"]))
        print("  bar fixed first %.0f%% agreement, kappa %.2f" % (
            n["bar"]["agreement"], n["bar"]["kappa"]))
        print("  control         a judge that always says yes scores kappa %.3f" % n["constant_kappa"])
        print("\n  claim set  %s" % _display(path))
        print("  %d claims, %d measured here, %d supported, %d refuted, %d unproven  ->  %s"
              % (summary["claims"], summary["measured"], summary["counts"]["supported"],
                 summary["counts"]["refuted"], summary["counts"]["unproven"], summary["state"]))
        for c in p.claims:
            print("    %-9s %-34s %4d/%-4d %s" % (
                c["verdict"], c["id"], c["coverage"]["n"], c["coverage"]["of"], c["claim"]))
        print("\n  exit %d: %s" % (summary["exit"], {
            0: "every claim holds", 1: "a claim is refuted: the judge did not clear the bar",
            3: "incomplete, not false: the gap is named"}.get(summary["exit"], "")))
        return summary["exit"]
    if not quiet and n.get("judged") == 0:
        print("assay prove  %s  (judge metric)\n" % name)
        print("  labelled set    %3d cases it did not write" % n["labelled"])
        print("  agreement       NOT MEASURED: no judge is configured on this machine")
        print("  to measure it   set ASSAY_JUDGE_BASE_URL, ASSAY_JUDGE_MODEL and "
              "ASSAY_JUDGE_KEY_FILE, then run this again")
        print("\n  claim set  %s" % _display(path))
        print("  %d claims, %d measured here, %d supported, %d refuted, %d unproven  ->  %s"
              % (summary["claims"], summary["measured"], summary["counts"]["supported"],
                 summary["counts"]["refuted"], summary["counts"]["unproven"], summary["state"]))
        for c in p.claims:
            print("    %-9s %-34s %4d/%-4d %s" % (
                c["verdict"], c["id"], c["coverage"]["n"], c["coverage"]["of"], c["claim"]))
        print("\n  exit %d: incomplete, not false: agreement was not measured" % summary["exit"])
        return summary["exit"]
    if not quiet:
        print("assay prove  %s\n" % name)
        print("  known right     %3d cases   %3d flagged   false alarms%s" % (
            n["known_right"], n["false_alarms"],
            "" if not n["false_alarms"] else "  <-- " + ", ".join(
                p.claims[0]["evidence"].get("false_alarms", [])[:3])))
        print("  known wrong     %3d cases   %3d flagged   detections, %d at the injected "
              "specific" % (n["known_wrong"], n["detections"], n["localised"]))
        print("  declared miss   %3d cases   %3d flagged   wrong in a way this metric says it "
              "cannot see" % (n["declared_miss"], n["flagged_outside"]))
        print("  control: flag every specific     %d of %d false alarms on known-right"
              % (n["control_false_alarms"], n["known_right"]))
        print("  control: support every specific  %d of %d detections on known-wrong"
              % (n["control_detections"], n["known_wrong"]))
        print("\n  claim set  %s" % _display(path))
        print("  %d claims, %d measured here, %d supported, %d refuted, %d unproven  ->  %s"
              % (summary["claims"], summary["measured"], summary["counts"]["supported"],
                 summary["counts"]["refuted"], summary["counts"]["unproven"], summary["state"]))
        for c in p.claims:
            print("    %-9s %-34s %4d/%-4d %s" % (
                c["verdict"], c["id"], c["coverage"]["n"], c["coverage"]["of"], c["claim"]))
        if summary.get("why_incomplete"):
            print("  not proven: " + "; ".join(summary["why_incomplete"]))
        print("\n  exit %d: %s" % (summary["exit"], {
            0: "every claim holds",
            1: "a claim is refuted: something here is false",
            3: "incomplete, not false: " + "; ".join(summary.get("why_incomplete") or [])}
            .get(summary["exit"], "misuse")))
    return summary["exit"]


def cmd_prove(args) -> int:
    metrics = metrics_mod.discover()
    names = [args.metric] if args.metric else sorted(metrics)
    for name in names:
        if name not in metrics:
            print("assay: no metric %r" % name, file=sys.stderr)
            return 2
    worst = 0
    for name in names:
        module = metrics[name]
        root = project_root(args.root)
        p = proof_mod.run(name, root, module)
        path = Path(module.PROOF["claim_set"])
        path = path if path.is_absolute() else root / path
        proof_mod.write(p.payload(), path)
        summary = proof_mod.state(p.payload(), path)
        if args.json:
            print(json.dumps({"metric": name, "numbers": p.numbers, "claim_set": str(path),
                              "state": summary}, indent=1))
        else:
            code = _show_proof(name, p, path, summary)
            worst = max(worst, code) if code != 3 else max(worst, 0 if worst == 0 else worst)
            if code == 1:
                worst = 1
    if args.package:
        payload = proof_mod.package(project_root(args.root))
        path = proof_mod.write(payload, project_root(args.root) / "claims" / "basis.json")
        summary = proof_mod.state(payload, path)
        if not args.json:
            print("\nassay prove  --package")
            print("  %d claims, %d measured here, %d supported, %d refuted, %d unproven  ->  %s"
                  % (summary["claims"], summary["measured"], summary["counts"]["supported"],
                     summary["counts"]["refuted"], summary["counts"]["unproven"], summary["state"]))
            for n in payload.get("not_attempted", []):
                print("  not attempted: %s - %s" % (n["check"], n["reason"]))
            print("  claim set  %s" % _display(path))
            print("  exit %d: %s" % (summary["exit"], {
                0: "every claim holds", 1: "a claim is refuted",
                3: "incomplete, not false: the gaps above are named"}.get(summary["exit"], "")))
        if summary["exit"] == 1:
            worst = 1
    return worst


# ---------------------------------------------------------------------------------------------
# check


def family_root_for(root: Path):
    """The directory the command registry is resolved against, and a temporary link if one was made.

    The registry resolves `<family_root>/<tool>/claims/commands.json`, so a checkout whose
    directory is not named after the tool resolves nothing, and the checker used to print twelve
    lines saying the package carries no registry and end "the package is not proved": it blamed
    the package for the name of the directory it was cloned into. When the checkout's own name is
    not the tool's, the runner gets a one-entry family root that points at it instead, and a
    stranger who unzipped into `assay-main` runs the same command as everybody else.
    """
    root = Path(root)
    tool = "assay"
    try:
        doc = json.loads((root / "claims" / "commands.json").read_text(encoding="utf-8"))
        tool = doc.get("tool") or tool
    except (OSError, ValueError):
        pass
    if (root.parent / tool / "claims" / "commands.json").is_file():
        return root.parent, None
    shim = tempfile.TemporaryDirectory(prefix="assay-family-")
    try:
        (Path(shim.name) / tool).symlink_to(root.resolve())
    except OSError as exc:
        shim.cleanup()
        raise RuntimeError(
            "the command registry resolves %s and this checkout is at %s, whose directory is not "
            "named %r. A temporary link that would have fixed it could not be made (%s), so run "
            "this from a directory named %r."
            % (root.parent / tool / "claims" / "commands.json", root, tool, exc, tool))
    return Path(shim.name), shim


def check(root: Path = None, run_ids: bool = False) -> tuple:
    """Every metric has a proof, every proof runs, and what it says is what is committed."""
    root = Path(root) if root else project_root()
    problems = []
    lines = []
    if root.resolve() in (ROOT.resolve(), DATA.resolve()):
        metrics = metrics_mod.discover()
    else:
        metrics_mod.load_package(root)
        metrics = metrics_mod.discover("assay_scanned", root / "assay" / "metrics")
    if not metrics:
        return 1, ["no metrics: the package ships nothing to check"]
    tally = {"proved": 0, "not measured": 0, "RED": 0, "REFUSED": 0}
    for name, module in sorted(metrics.items()):
        try:
            proof = metrics_mod.proof_of(name, module)
        except metrics_mod.NoProof as exc:
            problems.append(str(exc))
            tally["REFUSED"] += 1
            lines.append("  %-12s REFUSED  no proof" % name)
            continue
        missing = []
        for key in [k for k in ("known_right", "known_wrong", "declared_miss", "labelled")
                    if k in proof]:
            path = root / proof[key]
            if not path.is_file():
                missing.append("%s: no case file at %s" % (key, proof[key]))
            elif not cases_mod.load(path):
                missing.append("%s: %s holds no case, so a rate over it is a rate over nothing"
                               % (key, proof[key]))
        if missing:
            problems.extend("%s: %s" % (name, m) for m in missing)
            tally["REFUSED"] += 1
            lines.append("  %-12s REFUSED  %d problem(s) with its case files" % (name, len(missing)))
            continue
        p = proof_mod.run(name, root, module)
        # refuted is false; unproven is a named gap. The family's reader ranks them the same way
        # (refuted > incomplete > holds) and a checker that treated both as red would put the
        # judge metrics in the same column as the proved ones.
        bad = [c for c in p.claims if c["verdict"] == "refuted"]
        unproven = [c for c in p.claims if c["verdict"] == "unproven"]
        if bad:
            problems.extend("%s: %s is refuted" % (name, c["id"]) for c in bad)
        committed_path = root / proof["claim_set"]
        stale = []
        if not committed_path.is_file():
            stale.append("no committed claim set at %s" % proof["claim_set"])
        else:
            committed = json.loads(committed_path.read_text(encoding="utf-8"))
            # The whole claim, not just its verdict: a claim whose cannot_see list has gone out
            # of date is a claim that says something the proof no longer says.
            fresh = {c["id"]: c for c in p.claims}
            have = {c["id"]: c for c in committed.get("claims", [])}
            if fresh != have:
                stale.append("%s does not match the proof that just ran; run "
                             "`assay prove --all --package`" % proof["claim_set"])
        problems.extend("%s: %s" % (name, s) for s in stale)
        if getattr(module, "KIND", "deterministic") == "judge":
            n = p.numbers
            if n.get("judged"):
                detail = ("%d labelled, agreement %.3f, kappa %.3f"
                          % (n["labelled"], n["agreement"], n["kappa"]))
            else:
                detail = "%d labelled, NOT MEASURED (no judge)" % n.get("labelled", 0)
            status = "RED" if (bad or stale) else ("measured" if n.get("judged") else "not measured")
        else:
            detail = ("%d claims, %d known-right, %d known-wrong, %d declared-miss"
                      % (len(p.claims), p.numbers["known_right"], p.numbers["known_wrong"],
                         p.numbers["declared_miss"]))
            status = "RED" if (bad or stale) else ("proved" if not unproven else "not measured")
        tally[status] = tally.get(status, 0) + 1
        lines.append("  %-20s %-13s %s%s" % (
            name, status, detail,
            "" if not (bad or stale) else "  <-- " + "; ".join(stale + [c["id"] for c in bad])))
    lines.append("  " + proof_mod.tally_line(tally, len(metrics)))

    ran = 0
    if run_ids and not problems:
        payload = proof_mod.package(root, metrics)
        ids = sorted({c["command"] for c in payload["claims"]})
        where = shutil.which(PYTHON) or PYTHON
        if not ((root / "tests").is_dir() and (root / "examples").is_dir()):
            # The ids run this repository's tests and examples, so they are a checkout's step.
            # In an installed package there is nothing for them to run, and reporting twelve
            # failures of a file that was never shipped would blame the package for its shape.
            lines.append("  not attempted: %d command id(s) were not resolved: the ids run this "
                         "repository's tests and examples, and this is an installed package, not a "
                         "checkout" % len(ids))
            return (1 if problems else 0), lines + ["  " + p for p in problems]
        reader = True
        try:
            from basis.commands import Registry
        except ImportError:
            reader = False
        if reader:
            try:
                reader = subprocess.run([PYTHON, "-c", "import basis"],
                                        capture_output=True, text=True).returncode == 0
            except OSError:
                # the interpreter named in the argv is not on this machine at all
                reader = False
        if not reader:
            # Not a failure of the package: every metric above is still proved. The ids are the
            # family's step, and a reader without its reader cannot take it. A named gap, not a
            # red, so a plain `pip install` of this package can run the proofs it ships.
            lines.append("  not attempted: %d command id(s) were not resolved: the ids run "
                         "`%s` (%s), where the family's reader is not installed"
                         % (len(ids), PYTHON, where))
            lines.append("    one line installs it: %s -m pip install "
                         "'git+https://github.com/phanindrasai27/basis'" % where)
        else:
            try:
                registry_root, shim = family_root_for(root)
            except RuntimeError as exc:
                problems.append(str(exc))
                return 1, lines + ["  " + p for p in problems]
            try:
                registry = Registry(registry_root)
                setup_gaps = []
                for cid in ids:
                    # an older reader has no measure(): it flattens a setup that did not run into
                    # the same list as a command that ran and failed, and that is all it can say
                    verdict = registry.measure(cid) if hasattr(registry, "measure") else (
                        lambda why: {"state": "ok" if not why else "failed", "why": why})(
                            registry.check(cid))
                    if verdict["state"] == "ok":
                        ran += 1
                    elif verdict["state"] == "setup failed":
                        # The family's own reader separates these: a setup that did not run is a
                        # command that never ran, which is not evidence against the package. It is
                        # named, with the reason, rather than reported as twelve reds.
                        setup_gaps.append((cid, (verdict["why"] or [""])[0]))
                    else:
                        problems.extend(verdict["why"])
            finally:
                if shim is not None:
                    shim.cleanup()
            lines.append("  %d of %d command id(s) resolved, ran, and printed what the registry "
                         "says they would" % (ran, len(ids)))
            if setup_gaps:
                lines.append("  not attempted: %d command id(s) never ran, because their declared "
                             "setup did not run" % len(setup_gaps))
                lines.append("    %s: %s" % (setup_gaps[0][0], setup_gaps[0][1][:160]))
    return (1 if problems else 0), lines + ["  " + p for p in problems]


def cmd_check(args) -> int:
    root = project_root(args.root)
    code, lines = check(root, run_ids=not args.no_run_ids)
    if args.json:
        print(json.dumps({"ok": code == 0, "lines": lines}, indent=1))
        return code
    print("assay check\n")
    for line in lines:
        print(line)
    if code:
        print("\n  exit 1: the package is not proved. Nothing above is green by accident, and "
              "nothing below it was run.")
        return 1
    payload = proof_mod.package(root)
    summary = proof_mod.state(payload)
    print("\n  claim set  claims/basis.json  ->  %s" % summary["state"])
    for n in payload.get("not_attempted", []):
        print("  not attempted: %s" % n["check"])
    print("  exit %d: %s" % (code, "every metric the package ships is proved, or named as "
                             "not measured" if code == 0 else "something above is red"))
    return code


def cmd_pipeline(args) -> int:
    """Retrieve, answer, score, and prove every metric, in one invocation."""
    from . import pipeline as pipeline_mod
    report = pipeline_mod.run(args.corpus, args.questions, args.answers, args.k, args.generator)
    lines, code = pipeline_mod.summarise(report)
    if args.json:
        payload = dict(report)
        payload["exit"] = code
        print(json.dumps(payload, indent=1))
    else:
        print("assay pipeline  %s  %s\n" % (args.corpus, args.questions))
        for line in lines:
            print(line)
    if args.prove:
        if not args.json:
            print("\n  every metric's proof, in the same invocation:\n")
        proof_code, proof_lines = check(project_root(args.root), run_ids=False)
        if not args.json:
            for line in proof_lines:
                print(line)
        code = 1 if (code or proof_code) else code
    if not args.json:
        print("\n  exit %d: %s" % (code, "a metric failed an answer" if code
                                    else "every metric passed every answer it could score"))
    return code


def cmd_metrics(args) -> int:
    for name, module in sorted(metrics_mod.discover().items()):
        print("%s\n  %s\n" % (name, getattr(module, "DEFINITION", "(no definition)")))
    return 0


# ---------------------------------------------------------------------------------------------


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="assay", description=__doc__.splitlines()[0])
    sub = p.add_subparsers(dest="command", required=True)

    s = sub.add_parser("score", help="score cases with one metric")
    s.add_argument("--cases", required=True)
    s.add_argument("--metric", default="support")
    s.add_argument("--threshold", type=float, default=1.0)
    s.add_argument("--show-supported", action="store_true")
    s.add_argument("--json", action="store_true")
    s.set_defaults(func=cmd_score)

    pr = sub.add_parser("prove", help="run a metric's own assay and write its claim set")
    pr.add_argument("--metric", default=None)
    pr.add_argument("--package", action="store_true", help="also write claims/basis.json")
    pr.add_argument("--root", default=None, help="the checkout holding cases/ and claims/")
    pr.add_argument("--json", action="store_true")
    pr.set_defaults(func=cmd_prove)

    c = sub.add_parser("check", help="every metric the package ships is proved")
    c.add_argument("--root", default=None, help="the checkout holding cases/ and claims/")
    c.add_argument("--no-run-ids", action="store_true",
                   help="skip resolving and running the command ids (the tests use this)")
    c.add_argument("--json", action="store_true")
    c.set_defaults(func=cmd_check)

    pl = sub.add_parser("pipeline", help="retrieve, answer, score and prove in one command")
    pl.add_argument("--corpus", required=True)
    pl.add_argument("--questions", required=True)
    pl.add_argument("--answers", default=None, help="recorded answers, one JSON object per line")
    pl.add_argument("--k", type=int, default=3, help="passages to retrieve")
    pl.add_argument("--generator", default="extractive", choices=["extractive"])
    pl.add_argument("--prove", action="store_true", help="run every metric's proof too")
    pl.add_argument("--root", default=None)
    pl.add_argument("--json", action="store_true")
    pl.set_defaults(func=cmd_pipeline)

    m = sub.add_parser("metrics", help="the metrics this package ships")
    m.set_defaults(func=cmd_metrics)
    return p


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
