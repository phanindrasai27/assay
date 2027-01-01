"""judges: the model a judge metric asks, and the recording that stands in for one.

A judge metric has no rule to break, so it cannot be proved the way ``support`` is. What can be
measured is agreement with people, on a set the metric did not write. That needs two things this
module provides: a judge that answers, and a way to run the harness without one.

Three judges, and the difference between them is the point:

* ``ModelJudge`` asks a model over an OpenAI-compatible endpoint. It is configured by environment
  variable and refuses to construct without them, so a run that had no model cannot report a number
  as if it had one.
* ``RecordedJudge`` replays verdicts from a file. That is how the harness is tested, and how a run
  can be re-scored without paying for it twice.
* ``ConstantJudge`` says the same thing about every case. It is the control: a harness that reports
  a good kappa for a judge that never changes its mind is a harness that measures nothing.
"""
from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request
from pathlib import Path


class NotConfigured(Exception):
    """No judge is available. A metric that needs one reports this rather than a number."""


PROMPT = (
    "You are checking one answer against the sources it was given.\n\n"
    "Question: %(question)s\n\n"
    "Sources:\n%(sources)s\n\n"
    "Answer:\n%(answer)s\n\n"
    "Is every factual claim in the answer supported by the sources? Answer with one line, "
    "'VERDICT: yes' or 'VERDICT: no', then one sentence of reasoning."
)


class ModelJudge:
    """An OpenAI-compatible chat endpoint, configured from the environment and nothing else."""

    name = "model"

    def __init__(self, base_url: str, model: str, key: str, timeout: int = 60):
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.key = key
        self.timeout = timeout

    @classmethod
    def from_env(cls):
        base = os.environ.get("ASSAY_JUDGE_BASE_URL", "")
        model = os.environ.get("ASSAY_JUDGE_MODEL", "")
        key_file = os.environ.get("ASSAY_JUDGE_KEY_FILE", "")
        key = os.environ.get("ASSAY_JUDGE_KEY", "")
        if key_file and Path(key_file).is_file():
            key = Path(key_file).read_text(encoding="utf-8").strip()
        if not (base and model and key):
            return None
        return cls(base, model, key)

    def verdict(self, question, answer, sources, case_id=None):
        body = json.dumps({
            "model": self.model,
            "temperature": 0,
            "messages": [{"role": "user", "content": PROMPT % {
                "question": question or "(none)",
                "sources": "\n\n".join(sources),
                "answer": answer}}],
        }).encode("utf-8")
        request = urllib.request.Request(
            self.base_url + "/chat/completions", data=body,
            headers={"Content-Type": "application/json",
                     "Authorization": "Bearer " + self.key})
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                payload = json.loads(response.read().decode("utf-8"))
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
            raise NotConfigured("the judge endpoint failed: %s" % exc) from exc
        text = payload["choices"][0]["message"]["content"]
        found = re.search(r"VERDICT:\s*(yes|no)", text, re.I)
        if not found:
            return False, "the judge did not answer with a verdict: " + text.strip()[:120]
        return found.group(1).lower() == "yes", text.strip()


class RecordedJudge:
    """Verdicts from a file, keyed by case id: a run that can be re-scored for free."""

    name = "recorded"

    def __init__(self, path):
        self.path = Path(path)
        self.verdicts = {}
        for line in self.path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            row = json.loads(line)
            self.verdicts[str(row["id"])] = (bool(row["verdict"]), row.get("reason", ""))

    def verdict(self, question, answer, sources, case_id=None):
        if case_id is None or str(case_id) not in self.verdicts:
            raise NotConfigured("the recording has no verdict for case %r" % (case_id,))
        return self.verdicts[str(case_id)]


class ConstantJudge:
    """Says the same thing about every case. The control a harness has to fail."""

    name = "constant"

    def __init__(self, answer: bool = True):
        self.answer = answer

    def verdict(self, question, answer, sources, case_id=None):
        return self.answer, "constant"


def from_env():
    """The judge this machine can offer, or None. Never a judge with a made-up verdict."""
    return ModelJudge.from_env()
