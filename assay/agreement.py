"""agreement: how often a metric's verdict is the one a human wrote, and how much of that is luck.

A deterministic metric is proved by breaking a rule. A judge cannot be: its verdict is not decidable
from the case, so there is no rule to break and no proof by construction. What is left is the
question every reader of an eval metric actually has, which is whether it agrees with people. That
question has a standard answer and this module is it: agreement, Cohen's kappa, and a bootstrap
interval around both.

Kappa is here because agreement alone flatters. A judge that says yes to everything agrees with a
labelled set that is 90% positive 90% of the time, and has measured nothing. Kappa subtracts the
agreement chance would produce, so a constant judge scores 0 however favourable its set is.

The bar is fixed before the run and lives in the metric's PROOF, not here: this module reports the
numbers, and the caller decides whether they clear what it said in advance it would accept.
"""
from __future__ import annotations

import random
from dataclasses import dataclass, field
from typing import Sequence


@dataclass
class Agreement:
    n: int = 0
    agree: int = 0
    both_yes: int = 0
    both_no: int = 0
    metric_only: int = 0
    label_only: int = 0
    po: float = 0.0
    kappa: float = 0.0
    po_lo: float = 0.0
    po_hi: float = 0.0
    kappa_lo: float = 0.0
    kappa_hi: float = 0.0
    resamples: int = 0

    def as_dict(self):
        return {k: getattr(self, k) for k in (
            "n", "agree", "both_yes", "both_no", "metric_only", "label_only",
            "po", "kappa", "po_lo", "po_hi", "kappa_lo", "kappa_hi", "resamples")}

    def line(self):
        return ("%d cases, agreement %.3f [%.3f, %.3f], kappa %.3f [%.3f, %.3f]"
                % (self.n, self.po, self.po_lo, self.po_hi, self.kappa, self.kappa_lo,
                   self.kappa_hi))

    def clears(self, bar: dict) -> bool:
        """Whether the point estimates clear a bar fixed before the run."""
        if not self.n:
            return False
        return (self.po >= float(bar.get("agreement", 1.0))
                and self.kappa >= float(bar.get("kappa", 1.0)))


def kappa(metric: Sequence[bool], label: Sequence[bool]) -> float:
    """Cohen's kappa. Zero when the metric agrees only as often as chance would."""
    n = len(metric)
    if not n:
        return 0.0
    po = sum(1 for m, l in zip(metric, label) if m == l) / n
    yes_m = sum(1 for m in metric if m) / n
    yes_l = sum(1 for l in label if l) / n
    chance = yes_m * yes_l + (1 - yes_m) * (1 - yes_l)
    if chance >= 1.0:
        # both said the same thing about every case: there is no variation to explain, and the
        # honest answer is that kappa is undefined rather than 1.0
        return 0.0
    return (po - chance) / (1 - chance)


def measure(metric: Sequence[bool], label: Sequence[bool], resamples: int = 1000,
            seed: int = 7) -> Agreement:
    """Agreement and kappa, with a percentile bootstrap over the cases."""
    if len(metric) != len(label):
        raise ValueError("a verdict and a label per case: %d verdicts, %d labels"
                         % (len(metric), len(label)))
    out = Agreement(n=len(metric), resamples=resamples)
    for m, l in zip(metric, label):
        if m and l:
            out.both_yes += 1
        elif not m and not l:
            out.both_no += 1
        elif m:
            out.metric_only += 1
        else:
            out.label_only += 1
    out.agree = out.both_yes + out.both_no
    out.po = out.agree / out.n if out.n else 0.0
    out.kappa = kappa(metric, label)
    if not out.n:
        return out
    rng = random.Random(seed)
    pos, kap = [], []
    for _ in range(resamples):
        picks = [rng.randrange(out.n) for _ in range(out.n)]
        m = [metric[i] for i in picks]
        l = [label[i] for i in picks]
        pos.append(sum(1 for a, b in zip(m, l) if a == b) / out.n)
        kap.append(kappa(m, l))
    pos.sort()
    kap.sort()
    lo, hi = int(0.025 * len(pos)), int(0.975 * len(pos)) - 1
    out.po_lo, out.po_hi = pos[lo], pos[hi]
    out.kappa_lo, out.kappa_hi = kap[lo], kap[hi]
    return out
