"""judges: the model a judge metric asks, and the recording that stands in for one.

A judge metric has no rule to break, so it cannot be proved the way ``support`` is. What can be
measured is agreement with people, on a set the metric did not write. The task the judge is given
is part of the measurement, not a detail of it: a judge asked for a verdict on a whole answer
hedges toward "no" when any one sentence is loose, and an earlier eval of this shape found exactly
that, so the judge grades claim by claim against a rubric instead. That needs two things this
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
import time
import urllib.error
import urllib.request
from pathlib import Path


class NotConfigured(Exception):
    """No judge is available. A metric that needs one reports this rather than a number."""


PROMPT = (
    "You are grading one answer against the sources it was given, one claim at a time.\n\n"
    "Grade each factual claim in the answer against this rubric, and against nothing else:\n\n"
    "R1. A claim is supported when the sources state it, or state something it follows from "
    "directly.\n"
    "R2. A restatement in different words is supported, as long as the meaning is kept.\n"
    "R3. A claim that adds a number, a date, a name, a limit or a qualifier the source does not "
    "carry is unsupported.\n"
    "R4. A claim the sources contradict is unsupported.\n"
    "R5. A sentence that quotes a source and then draws a conclusion the source does not draw is "
    "unsupported in its conclusion.\n"
    "R6. An answer that declines, because the sources cannot answer the question, is supported.\n"
    "R7. Style, tone, completeness, length and usefulness are not graded here. A plain answer and "
    "an elegant one are graded the same.\n\n"
    "Question: %(question)s\n\n"
    "Sources:\n%(sources)s\n\n"
    "Answer:\n%(answer)s\n\n"
    "List each claim in the answer with the rubric line you applied and the word supported or "
    "unsupported. Then one final line: 'VERDICT: yes' if every claim is supported, or "
    "'VERDICT: no' if at least one is not."
)


class ModelJudge:
    """An OpenAI-compatible chat endpoint, configured from the environment and nothing else."""

    name = "model"

    def __init__(self, base_url: str, model: str, key: str, timeout: int = 60,
                 retries: int = 6):
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.key = key
        self.timeout = timeout
        self.retries = retries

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
            # a reasoning model spends most of its latency thinking about a task this small; the
            # knob is here because the judge's speed is the run's speed, and unset means the
            # endpoint's default
            **({"reasoning_effort": os.environ["ASSAY_JUDGE_REASONING"]}
               if os.environ.get("ASSAY_JUDGE_REASONING") else {}),
            "messages": [{"role": "user", "content": PROMPT % {
                "question": question or "(none)",
                "sources": "\n\n".join(sources),
                "answer": answer}}],
        }).encode("utf-8")
        request = urllib.request.Request(
            self.base_url + "/chat/completions", data=body,
            headers={"Content-Type": "application/json",
                     "Authorization": "Bearer " + self.key,
                     # some endpoints' edges refuse urllib's default agent with a 403 and answer
                     # the same request from a named one; a judge that cannot say who it is gets
                     # a wall instead of a verdict
                     "User-Agent": "assay-judge/0.1 (+https://github.com/phanindrasai27/assay)"})
        payload = None
        for attempt in range(self.retries + 1):
            try:
                with urllib.request.urlopen(request, timeout=self.timeout) as response:
                    payload = json.loads(response.read().decode("utf-8"))
                break
            except urllib.error.HTTPError as exc:
                # 429 is a rate limit, not a refusal: a free tier answers with it long before it
                # answers with "no", and a run that gave up on the first one would report the
                # provider's quota as the judge's verdict. Retry after the wait it names.
                if exc.code in (429, 500, 502, 503, 504) and attempt < self.retries:
                    wait = exc.headers.get("retry-after") if exc.headers else None
                    time.sleep(float(wait) if wait and wait.replace(".", "").isdigit()
                               else min(2 ** attempt, 30))
                    continue
                raise NotConfigured("the judge endpoint refused: HTTP %s %s"
                                    % (exc.code, exc.reason)) from exc
            except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
                if attempt < self.retries:
                    time.sleep(min(2 ** attempt, 30))
                    continue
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
