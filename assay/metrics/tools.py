"""tools: every tool call in an answer is one the case declared, with the arguments it declares.

The other structured-output failure a production system hits: a planner emits a call to a tool that
does not exist, forgets an argument the tool needs, sends a string where the tool wants an integer,
or invents an argument the tool will reject. All four are decidable against the tool's own
declaration, so the proof is exact and the case set can break one rule at a time.

The declaration is the shape a function-calling schema has: a name, and parameters with a type and
whether they are required. ``strict`` on a tool means an argument the declaration does not name is
an error rather than an extra.
"""
from __future__ import annotations

import json

from ..cases import Case
from .support import Finding, Result

NAME = "tools"
LABEL = "argument check(s) satisfied"

DEFINITION = (
    "Every tool call in an answer names a tool the case declared, supplies every required "
    "argument, supplies no argument the tool does not declare when the tool is strict, and gives "
    "each argument the declared type. The score is checks satisfied over checks made."
)

PROOF = {
    "command": "assay.proof-tools",
    "claim_set": "claims/proof-tools.json",
    "threshold": 1.0,
    "known_right": "cases/tools/good.jsonl",
    "known_wrong": "cases/tools/bad.jsonl",
    "declared_miss": "cases/tools/misses.jsonl",
}

CANNOT_SEE = [
    "whether the right tool was chosen for the job, which is a question about intent and not "
    "about the declaration",
    "whether an argument's value is a good one: the declared type is checked, the value is not",
    "the order of the calls, and whether one call's result was needed before the next",
    "a tool whose runtime schema differs from the declaration the case carries",
    "a call written as prose rather than JSON, which is not a tool call this metric can read",
]

TYPES = {
    "string": str,
    "number": (int, float),
    "integer": int,
    "boolean": bool,
    "array": list,
    "object": dict,
}


def _calls(answer: str):
    """The tool calls in an answer: a list, or an object with a tool_calls key."""
    document = json.loads(answer)
    if isinstance(document, dict):
        calls = document.get("tool_calls", document.get("calls"))
        if calls is None and "name" in document:
            return [document]
        return calls if isinstance(calls, list) else []
    return document if isinstance(document, list) else []


def score(case: Case, threshold: float = 1.0) -> Result:
    result = Result(case_id=case.id)
    declared = {t["name"]: t for t in case.extra.get("tools") or []}
    if not declared:
        result.verdict = "not_applicable"
        return result
    try:
        calls = _calls(case.answer)
    except json.JSONDecodeError as exc:
        result.findings.append(Finding(case.answer.strip()[:60], "tools", False, "parse", "",
                                       "", "not JSON: %s" % exc))
        result.verdict = "fail"
        result.score = 0.0
        return result
    if not calls:
        result.verdict = "not_applicable"
        return result

    for index, call in enumerate(calls):
        label = "call[%d]" % index
        if not isinstance(call, dict) or not isinstance(call.get("name"), str):
            result.findings.append(Finding(label, "tools", False, "shape", "", "",
                                           "a call is an object with a name"))
            continue
        name = call["name"]
        tool = declared.get(name)
        if tool is None:
            result.findings.append(Finding(name, "tools", False, "declared", "", "",
                                           "no tool by this name is declared for this case"))
            continue
        result.findings.append(Finding(name, "tools", True, "declared", "", "",
                                       "the tool is declared"))
        arguments = call.get("arguments") or call.get("args") or {}
        if not isinstance(arguments, dict):
            result.findings.append(Finding(name, "tools", False, "shape", "", "",
                                           "arguments is not an object"))
            continue
        parameters = tool.get("parameters", {})
        for key, spec in parameters.items():
            if spec.get("required") and key not in arguments:
                result.findings.append(Finding("%s.%s" % (name, key), "tools", False, "required",
                                               "", "", "required argument missing"))
            elif key in arguments:
                expected = spec.get("type")
                value = arguments[key]
                if expected in TYPES and not isinstance(value, TYPES[expected]):
                    result.findings.append(Finding(
                        "%s.%s" % (name, key), "tools", False, "type", "", "",
                        "expected %s, got %s" % (expected, type(value).__name__)))
                else:
                    result.findings.append(Finding("%s.%s" % (name, key), "tools", True, "type",
                                                   "", "", "argument matches its declaration"))
        if tool.get("strict"):
            for key in arguments:
                if key not in parameters:
                    result.findings.append(Finding("%s.%s" % (name, key), "tools", False,
                                                   "additional", "", "",
                                                   "the tool is strict and does not declare this "
                                                   "argument"))
    if not result.findings:
        result.verdict = "not_applicable"
        return result
    result.score = result.supported / result.total
    result.verdict = "pass" if result.score >= threshold else "fail"
    return result
