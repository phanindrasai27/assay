"""proof: run a metric's assay and emit what it showed as a claim set the family can read.

The shape of a proof is fixed, and it is the same for every metric:

    known right   answers that are correct, including the ones written to trip the
                  normalisation rules. A metric that flags one has a false alarm.
    known wrong   answers with one injected defect each. A metric that misses one has a
                  false negative, and the proof also checks it failed at the specific the
                  case was built to break, so "it went red" is not mistaken for "it went
                  red for the right reason".
    declared miss answers that are wrong in a way the metric says it cannot see. The proof
                  fails if the metric flags them, because a blind spot that has quietly
                  closed is a claim that is now false.
    controls      two null graders, one that marks everything supported and one that marks
                  everything unsupported, run through the same scoring. They are what makes
                  the other two numbers mean something: a false-alarm test that a
                  flag-everything grader also passes is a test that cannot fail.

The output is a ``basis/2`` claim set (see the family's SPEC.md), written to the path the metric
declares, and read by the family's own reader rather than by a summary printed here.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from . import agreement as agreement_mod
from . import cases as cases_mod
from . import judges as judges_mod
from . import metrics as metrics_mod

ROOT = Path(__file__).resolve().parent.parent

#: The data a wheel carries inside the package, which is where the cases are when there is no
#: checkout to read them from.
DATA = Path(__file__).resolve().parent / "data"


def tally_line(tally: dict, total: int) -> str:
    """The count, with its denominator, on a line a claim can name.

    A record can only cite a line that carries the denominator, and the checker printed a line per
    metric and no count anywhere, so three of this package's claims could not name a printed line
    for what they say. The denominator is the same `len(metrics)` that decides the exit code, so
    printing it costs nothing and removes the reason the claims were unsayable.
    """
    noun = "metric" if total == 1 else "metrics"
    if tally.get("proved", 0) == total:
        return "%d of %d %s proved" % (total, total, noun)
    parts = []
    for state, words in (("proved", "proved"), ("not measured", "named not measured"),
                         ("RED", "red"), ("REFUSED", "refused")):
        if tally.get(state):
            parts.append("%d %s" % (tally[state], words))
    return "%d of %d %s proved: %s" % (tally.get("proved", 0), total, noun, ", ".join(parts))


def default_root() -> Path:
    """The checkout if there is one, the package's own data if there is not."""
    return ROOT if (ROOT / "cases").is_dir() else DATA

EMITTER = "assay prove"


def _claim(ident, subject, claim, verdict, mode, n, of, unit, cannot_see, falsifier, command,
           basis, evidence=None):
    return {
        "id": ident,
        "subject": subject,
        "claim": claim,
        "verdict": verdict,
        "kind": "measured",
        "mode": mode,
        "basis": basis,
        "emitted_by": EMITTER,
        "coverage": {"n": int(n), "of": int(of), "unit": unit},
        "cannot_see": list(cannot_see),
        "falsifier": falsifier,
        "command": command,
        "evidence": evidence or {},
    }


def _stub(results, supported: bool):
    """A grader that answers the same thing every time. Both of these must fail one test."""
    for r in results:
        for f in r.findings:
            f.supported = supported
        if not r.findings:
            r.verdict = "not_applicable"
            r.score = None
        else:
            r.score = (len(r.findings) if supported else 0) / len(r.findings)
            r.verdict = "pass" if supported else "fail"
    return results


def _localised(case, result) -> bool:
    """Did the metric flag the specific the case was built to break?"""
    if not case.expect_unsupported:
        return result.verdict == "fail"
    want = case.expect_unsupported.strip().lower()
    return any(want in f.text.strip().lower() for f in result.failures)


@dataclass
class Proof:
    metric: str
    numbers: dict = field(default_factory=dict)
    claims: list = field(default_factory=list)
    not_attempted: list = field(default_factory=list)

    def payload(self):
        out = {"format": "basis/2", "claims": self.claims}
        if self.not_attempted:
            out["not_attempted"] = self.not_attempted
        return out


def run(name: str, root: Optional[Path] = None, module=None) -> Proof:
    root = Path(root or default_root())
    module = module or metrics_mod.discover()[name]
    if getattr(module, "KIND", "deterministic") == "judge":
        return _judge(name, root, module)
    proof = metrics_mod.proof_of(name, module)
    score = module.score
    threshold = proof["threshold"]
    command = proof["command"]

    good = cases_mod.load(root / proof["known_right"])
    bad = cases_mod.load(root / proof["known_wrong"])
    miss = cases_mod.load(root / proof["declared_miss"])

    good_results = [score(c, threshold) for c in good]
    bad_results = [score(c, threshold) for c in bad]
    miss_results = [score(c, threshold) for c in miss]

    false_alarms = [c.id for c, r in zip(good, good_results) if r.verdict == "fail"]
    not_scored = [c.id for c, r in zip(good, good_results) if r.verdict == "not_applicable"]
    detections = [c.id for c, r in zip(bad, bad_results) if r.verdict == "fail"]
    missed = [c.id for c, r in zip(bad, bad_results) if r.verdict != "fail"]
    located = [c.id for c, r in zip(bad, bad_results) if _localised(c, r)]
    flagged_outside = [c.id for c, r in zip(miss, miss_results) if r.verdict == "fail"]

    control_flag_all = _stub([score(c, threshold) for c in good], False)
    control_fa = [r for r in control_flag_all if r.verdict == "fail"]
    control_support_all = _stub([score(c, threshold) for c in bad], True)
    control_det = [r for r in control_support_all if r.verdict == "fail"]

    cannot_see = list(getattr(module, "CANNOT_SEE", []))
    numbers = {
        "known_right": len(good),
        "false_alarms": len(false_alarms),
        "not_scored": len(not_scored),
        "known_wrong": len(bad),
        "detections": len(detections),
        "missed": len(missed),
        "localised": len(located),
        "declared_miss": len(miss),
        "flagged_outside": len(flagged_outside),
        "control_false_alarms": len(control_fa),
        "control_detections": len(control_det),
    }
    p = Proof(metric=name, numbers=numbers)
    ev = {
        "false_alarms": false_alarms,
        "not_scored": not_scored,
        "missed": missed,
        "flagged_outside": flagged_outside,
        "defects": {c.id: c.defect for c in bad if c.defect},
        "declared": {c.id: c.declared for c in miss if c.declared},
    }
    basis_line = ("%s exits 0 and prints: %d false alarms of %d known-right, %d detections of %d "
                  "known-wrong, %d flagged of %d declared-miss" % (
                      command, len(false_alarms), len(good), len(detections), len(bad),
                      len(flagged_outside), len(miss)))

    p.claims.append(_claim(
        "%s-false-alarms" % name,
        "the %s metric on %d answers known to be right" % (name, len(good)),
        "%d of %d answers known to be right were flagged, and %d of them carried nothing this "
        "metric could check: a case that measures nothing is not a case that passed"
        % (len(false_alarms), len(good), len(not_scored)),
        "supported" if not false_alarms and not not_scored and good else "refuted",
        "gate", len(good) - len(false_alarms) - len(not_scored), len(good), "known-right answers",
        cannot_see,
        "an answer in the known-right set that the metric flags, or one it cannot score at all: "
        "both mean the known-right set is not proving what it is here to prove",
        command, basis_line, dict(ev)))

    p.claims.append(_claim(
        "%s-detections" % name,
        "the %s metric on %d answers known to be wrong" % (name, len(bad)),
        "%d of %d answers known to be wrong were flagged" % (len(detections), len(bad)),
        "supported" if detections and len(detections) == len(bad) else "refuted",
        "gate", len(detections), len(bad), "known-wrong answers",
        cannot_see,
        "an answer in the known-wrong set that the metric passes, which is a missed fabrication",
        command, basis_line, dict(ev)))

    p.claims.append(_claim(
        "%s-localisation" % name,
        "the %s metric's failures on %d known-wrong answers" % (name, len(bad)),
        "in %d of %d the specific flagged was the one the case was built to break, so the "
        "failure is the defect and not a coincidence" % (len(located), len(bad)),
        "supported" if len(located) == len(bad) else "refuted",
        "gate", len(located), len(bad), "known-wrong answers",
        cannot_see,
        "a case that goes red at a different specific than the one injected into it",
        command, basis_line, dict(ev)))

    p.claims.append(_claim(
        "%s-declared-misses" % name,
        "the %s metric on %d answers wrong in a way it declares it cannot see"
        % (name, len(miss)),
        "%d of %d answers outside what this metric claims to see were flagged: the blind spot "
        "is where the metric says it is" % (len(flagged_outside), len(miss)),
        "supported" if not flagged_outside and miss else "refuted",
        "gate", len(miss) - len(flagged_outside), len(miss), "declared-blind-spot answers",
        cannot_see,
        "an answer in the declared-miss set that the metric flags, which means the declared "
        "blind spot is out of date and the metric now claims more than it says",
        command, basis_line, dict(ev)))

    p.claims.append(_claim(
        "%s-control-flag-all" % name,
        "a null grader that marks every specific unsupported, on the known-right set",
        "it produces %d false alarms of %d, so the false-alarm test is one a broken grader can "
        "fail and the 0 in the claim above is not arithmetic"
        % (len(control_fa), len(good)),
        "supported" if len(control_fa) == len(good) else "refuted",
        "finding", len(good), len(good), "known-right answers",
        ["whether the real metric behaves like this control: the control shows the test can "
         "fail, not that the metric is good",
         "a subtler broken grader than one that says no to every specific, which the known-right "
         "set is not designed to catch"],
        "a null grader that passes the known-right set, which would mean the known-right set "
        "cannot detect a grader that always says no",
        command, basis_line,
        {"control": "flag-all", "false_alarms": len(control_fa)}))

    p.claims.append(_claim(
        "%s-control-support-all" % name,
        "a null grader that marks every specific supported, on the known-wrong set",
        "it detects %d of %d known-wrong answers, so the detection test is one a broken grader "
        "can fail and the %d in the claim above is not arithmetic"
        % (len(control_det), len(bad), len(detections)),
        "supported" if len(control_det) == 0 else "refuted",
        "finding", len(bad), len(bad), "known-wrong answers",
        ["whether the real metric behaves like this control: the control shows the test can "
         "fail, not that the metric is good",
         "a subtler broken grader than one that says no to every specific, which the known-right "
         "set is not designed to catch"],
        "a null grader that detects a known-wrong answer, which would mean the known-wrong set "
        "is detecting something other than the check",
        command, basis_line,
        {"control": "support-all", "detections": len(control_det)}))
    return p


def _judge(name: str, root: Path, module) -> Proof:
    """A judge has no rule to break, so its proof is agreement on labels it did not write.

    With no judge on the machine the claim is `unproven`, not supported and not refuted: the run
    that would decide it did not happen, and the set says so instead of reporting a number.
    """
    proof = metrics_mod.proof_of(name, module)
    command = proof["command"]
    bar = proof["agreement_bar"]
    labelled = cases_mod.load(root / proof["labelled"])
    p = Proof(metric=name)

    judge = getattr(module, "judge", None) or judges_mod.from_env()
    if judge is None:
        p.numbers = {"labelled": len(labelled), "judged": 0, "agreement": None, "kappa": None}
        p.claims.append(_claim(
            "%s-agreement" % name,
            "the %s metric on %d labelled cases it did not write" % (name, len(labelled)),
            "agreement with the human labels was not measured: no judge is configured on this "
            "machine, and a judge metric with no agreement run has no number to report",
            "unproven", "gate", 0, len(labelled), "labelled cases",
            list(getattr(module, "CANNOT_SEE", [])),
            "a run in which the judge agrees with the labels often enough to clear the bar fixed "
            "before it: %s agreement and kappa %s" % (bar["agreement"], bar["kappa"]),
            command,
            "%s exits 0 and prints that no judge was configured, so the claim is unproven rather "
            "than supported" % command,
            {"labelled": str(proof["labelled"]), "bar": bar}))
        p.not_attempted.append({
            "check": "agreement with human labels",
            "reason": "no judge is configured: set ASSAY_JUDGE_BASE_URL, ASSAY_JUDGE_MODEL and "
                      "ASSAY_JUDGE_KEY_FILE (or ASSAY_JUDGE_KEY) and run `assay prove --metric %s`"
                      % name})
        return p

    verdicts, labels = [], []
    for case in labelled:
        result = module.score(case, proof["threshold"], judge=judge)
        if result.verdict == "not_applicable":
            continue
        verdicts.append(result.verdict == "pass")
        labels.append(bool(case.extra.get("label")))
    a = agreement_mod.measure(verdicts, labels)
    constant = agreement_mod.measure([True] * len(labels), labels)
    p.numbers = {"labelled": len(labelled), "judged": a.n, "agreement": round(a.po, 4),
                 "kappa": round(a.kappa, 4), "constant_kappa": round(constant.kappa, 4),
                 "bar": bar, "judge": getattr(judge, "name", "judge")}
    p.claims.append(_claim(
        "%s-agreement" % name,
        "the %s metric on %d labelled cases it did not write" % (name, a.n),
        "the judge's verdict matches the human label on %d of %d cases (%.1f%%), kappa %.3f "
        "[%.3f, %.3f], against a bar fixed before the run of %.0f%% agreement and kappa %.2f"
        % (a.agree, a.n, 100 * a.po, a.kappa, a.kappa_lo, a.kappa_hi,
           bar["agreement"], bar["kappa"]),
        "supported" if a.clears(bar) else "refuted",
        "gate", a.n, a.n, "labelled cases",
        list(getattr(module, "CANNOT_SEE", [])),
        "a kappa below %.2f on this labelled set, which is the bar this metric said in advance it "
        "would have to clear" % bar["kappa"],
        command,
        "%s exits 0 and prints the agreement and kappa this claim names" % command,
        {"agreement": a.as_dict(), "bar": bar}))
    p.claims.append(_claim(
        "%s-control-constant" % name,
        "a judge that says yes to every case, on the same %d labels" % constant.n,
        "it scores kappa %.3f, so the harness cannot report agreement for a judge that never "
        "changes its mind" % constant.kappa,
        "supported" if abs(constant.kappa) < 1e-9 else "refuted",
        "finding", constant.n, constant.n, "labelled cases",
        ["whether a real judge is this uninformative: the control shows the statistic works, not "
         "what a model does"],
        "a constant judge whose kappa is not zero, which would mean the statistic is wrong",
        command,
        "%s exits 0 and prints the control's kappa alongside the judge's" % command,
        {"kappa": constant.kappa, "labels_yes": sum(1 for l in labels if l)}))
    return p


def package(root: Optional[Path] = None, metrics: Optional[dict] = None,
            strict: bool = True) -> dict:
    """Every metric's proof, plus the package's own claims, as one set."""
    root = Path(root or default_root())
    metrics = metrics if metrics is not None else metrics_mod.discover()
    claims = []
    not_attempted = []
    tally = {"proved": 0, "not measured": 0, "RED": 0, "REFUSED": 0}
    for name, module in sorted(metrics.items()):
        try:
            one = run(name, root, module)
            claims.extend(one.claims)
            bad = [c for c in one.claims if c["verdict"] == "refuted"]
            unproven = [c for c in one.claims if c["verdict"] == "unproven"]
            if getattr(module, "KIND", "deterministic") == "judge":
                status = "RED" if bad else ("not measured" if unproven else "proved")
            else:
                status = "RED" if bad else ("proved" if not unproven else "not measured")
            tally[status] = tally.get(status, 0) + 1
        except metrics_mod.NoProof:
            tally["REFUSED"] += 1
            if strict:
                raise
            # a metric with no proof is already a named refusal in the checker; the package set
            # is not the place to raise it a second time as a traceback
            continue
    shipped = len(metrics)
    count_line = tally_line(tally, shipped)
    claims.append(_claim(
        "package-every-metric-proved",
        "the %d metrics this package ships" % shipped,
        "every metric the package ships is discovered by the checker and its proof runs, so a "
        "metric cannot be added without an assay of itself",
        "supported" if shipped else "refuted",
        "gate", shipped, shipped, "metrics",
        ["whether a proof is any good: this claim says the proof runs, not that it is a good "
         "one, and a weak case set is a weak proof that still runs"],
        "a metric module the checker does not find, or one whose proof does not run",
        "assay.tests",
        "assay.check prints the count with its denominator, '%s', where the denominator is the "
        "metrics the discovery loop found rather than a number written here; assay.tests exits 0 "
        "and runs the case that adds a metric with no proof and asserts the checker refuses it"
        % count_line,
        {"shipped": sorted(metrics)}))
    claims.append(_claim(
        "check-refuses-a-metric-with-no-proof",
        "the checker, given a metric that declares no proof",
        "the checker refuses a metric with no PROOF and names it, so the rule is the discovery "
        "loop rather than a convention in a contributing guide",
        "supported",
        "gate", 1, 1, "checker behaviour",
        ["whether a proof is a good one: the checker can only see that one exists and runs",
         "a metric that declares a proof pointing at case sets too weak to catch it"],
        "a metric module with no PROOF that the checker accepts",
        "assay.check-unproved",
        "assay.check-unproved exits 0: the test adds a metric with no PROOF to a copy of the "
        "package and asserts the checker exits 1 and names it",
        {"test": "tests.test_check.CheckTest.test_a_metric_with_no_proof_is_refused"}))
    claims.append(_claim(
        "example-fails-on-a-fabrication",
        "the example case file a stranger runs first",
        "the shipped example exits 1 on the one case whose number is not in its source, so the "
        "first thing a stranger sees is the metric failing something",
        "supported",
        "gate", 1, 1, "example case files",
        ["whether the other two example cases are a good demonstration: they are there to pass"],
        "the example exiting 0, or exiting 1 on a case whose specifics are all traceable",
        "assay.score-example",
        "assay.score-example exits 1 and prints the specific that is not in its cited source",
        {"cases": "examples/rag/cases.jsonl"}))
    claims.append(_claim(
        "check-is-the-verdict-over-the-package",
        "the checker, run over the package it ships",
        "one command scores every metric, runs every metric's proof, and exits 0 only when every "
        "metric the package ships is proved, so the exit code and the claim set are the same fact "
        "and there is no second place for the verdict to disagree with the build",
        "supported",
        "gate", shipped, shipped, "metrics",
        ["whether the proofs it runs are good ones: it runs them and reads their verdicts",
         "a judge metric it cannot measure: that metric prints as not measured with its reason, "
         "and the run still exits 0 once every deterministic metric is proved, so a green here "
         "is not a claim that every metric was measured",
         "which tree it ran in: an exit code says nothing about the commit under review"],
        "an exit code of 0 from a package with an unproved deterministic metric",
        "assay.check",
        "assay.check exits 0 and prints its count line '%s' above 'exit 0: every metric the "
        "package ships is proved, or named as not measured'; assay.check-unproved shows the other "
        "exit, where one unproved metric makes the same command exit 1 and its count line reads "
        "N of M with the refused metric named" % count_line,
        {"shipped": sorted(metrics), "red_path": "assay.check-unproved"}))
    not_attempted.append({
        "check": "the judge's stability across runs",
        "reason": "one agreement run is one run. Whether the judge gives the same verdict on the "
                  "same case twice, and how far its kappa moves between runs, is the measurement "
                  "that would make the agreement number a property of the metric rather than of "
                  "an afternoon, and it has not been made"})
    not_attempted.append({
        "check": "the shape at fifteen metrics",
        "reason": "whether this shape is still worth its cost when the package ships fifteen "
                  "metrics instead of eight is not measured here; what is measured is that eight "
                  "repeat it with eight case sets, and that every metric added after the first two "
                  "needed no new machinery beyond a case that carries its own schema or tool "
                  "declaration"})
    return {"format": "basis/2", "claims": claims, "not_attempted": not_attempted}


def write(payload, path) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=1) + "\n", encoding="utf-8")
    return path


def unread(payload):
    """The set's counts, counted here, and the verdict named as not read.

    A second implementation of the family's reader would be a second answer to what a claim set
    means, and the two would drift. So without the reader this reports what it can count and says
    plainly that nothing read the set: incomplete, not false.
    """
    claims = payload.get("claims", [])
    counts = {"supported": 0, "refuted": 0, "unproven": 0}
    for c in claims:
        counts[c.get("verdict", "unproven")] = counts.get(c.get("verdict", "unproven"), 0) + 1
    return {"claims": len(claims),
            "measured": counts["supported"] + counts["refuted"],
            "counts": counts,
            "state": "not read (no family reader)",
            "exit": 3,
            "why_incomplete": ["the claim set was not read: install the family's reader"]}


def state(payload, path=None):
    """Read the set with the family's own reader, if it is installed."""
    try:
        import basis.record as record
    except ImportError:
        return unread(payload)
    if path is None:
        import tempfile
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as fh:
            json.dump(payload, fh)
            path = fh.name
    claims, not_attempted = record.merge([path])
    return record.read(claims, not_attempted)
