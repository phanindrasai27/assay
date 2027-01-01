"""schema: the answer is JSON, and it has the shape the case declared.

The cheapest metric here and the one a production system hits first: an extractor, a router or a
tool planner returns JSON, and the question is whether the JSON has the shape the code downstream
expects. Nothing about it needs a model, so the proof is exact: a document that conforms, and
documents that break one rule each, one case per rule.

The schema is the subset a JSON Schema reader needs to answer that question and no more: ``type``,
``properties``, ``required``, ``items``, ``enum``, ``additionalProperties: false``. A schema using
anything outside that subset is refused rather than half-read, because a checker that silently
ignores the half it does not understand reports a pass it cannot defend.
"""
from __future__ import annotations

import json

from ..cases import Case
from .support import Finding, Result

NAME = "schema"
LABEL = "check(s) satisfied"

DEFINITION = (
    "An answer parses as JSON and conforms to the schema the case declares: every required "
    "property is present, every value has its declared type, every enum value is allowed, and no "
    "property appears that the schema forbids. The score is checks satisfied over checks made."
)

PROOF = {
    "command": "assay.proof-schema",
    "claim_set": "claims/proof-schema.json",
    "threshold": 1.0,
    "known_right": "cases/schema/good.jsonl",
    "known_wrong": "cases/schema/bad.jsonl",
    "declared_miss": "cases/schema/misses.jsonl",
}

CANNOT_SEE = [
    "whether the values are right: a document with every field correct in type and every value "
    "wrong passes",
    "a constraint outside the subset this reads: $ref, oneOf, anyOf, allOf, pattern, minimum, "
    "format and dependencies are refused as a schema this metric cannot read, not checked",
    "a property the schema allows but the system downstream cannot use",
    "whether the answer's JSON is the answer: a valid document wrapped in prose is not parsed, "
    "and the case says so rather than the metric guessing",
]

TYPES = {
    "string": str,
    "number": (int, float),
    "integer": int,
    "boolean": bool,
    "array": list,
    "object": dict,
    "null": type(None),
}

SUPPORTED_KEYS = {"type", "properties", "required", "items", "enum", "additionalProperties",
                  "description", "title", "$schema", "definitions", "$defs"}


class Unreadable(Exception):
    """A schema this metric does not read. Refused, never half-checked."""


def _walk(value, schema, path, findings):
    if not isinstance(schema, dict):
        raise Unreadable("%s: the schema for this path is not an object" % (path or "$"))
    unknown = set(schema) - SUPPORTED_KEYS
    if unknown:
        raise Unreadable("%s: the schema uses %s, which this metric does not read"
                         % (path or "$", ", ".join(sorted(unknown))))
    expected = schema.get("type")
    if expected:
        kinds = expected if isinstance(expected, list) else [expected]
        if not any(isinstance(value, TYPES[k]) for k in kinds if k in TYPES):
            findings.append(Finding(path or "$", "schema", False, "type", "",
                                    "", "expected %s, got %s"
                                    % (" or ".join(kinds), type(value).__name__)))
            return
    if "enum" in schema:
        allowed = schema["enum"]
        if value not in allowed:
            findings.append(Finding(path or "$", "schema", False, "enum", "",
                                    "", "value is not one of %s" % allowed))
        else:
            findings.append(Finding(path or "$", "schema", True, "enum", "", "",
                                    "value is one of the declared values"))
    if isinstance(value, dict):
        for name in schema.get("required", []):
            if name not in value:
                findings.append(Finding("%s.%s" % (path, name) if path else name, "schema",
                                        False, "required", "", "", "required property missing"))
            else:
                findings.append(Finding("%s.%s" % (path, name) if path else name, "schema",
                                        True, "required", "", "", "required property present"))
        properties = schema.get("properties", {})
        for name, item in value.items():
            child = "%s.%s" % (path, name) if path else name
            if name in properties:
                _walk(item, properties[name], child, findings)
            elif schema.get("additionalProperties") is False:
                findings.append(Finding(child, "schema", False, "additional", "", "",
                                        "property is not in the schema and additionalProperties "
                                        "is false"))
    if isinstance(value, list) and "items" in schema:
        for i, item in enumerate(value):
            _walk(item, schema["items"], "%s[%d]" % (path, i), findings)


def score(case: Case, threshold: float = 1.0) -> Result:
    result = Result(case_id=case.id)
    schema = case.extra.get("schema")
    if not schema:
        result.verdict = "not_applicable"
        return result
    try:
        document = json.loads(case.answer)
    except json.JSONDecodeError as exc:
        result.findings.append(Finding(case.answer.strip()[:60], "schema", False, "parse", "",
                                       "", "not JSON: %s" % exc))
        result.verdict = "fail"
        result.score = 0.0
        return result
    result.findings.append(Finding("$", "schema", True, "parse", "", "", "parses as JSON"))
    try:
        _walk(document, schema, "", result.findings)
    except Unreadable as exc:
        result.findings.append(Finding("$", "schema", False, "schema", "", "", str(exc)))
    result.score = result.supported / result.total
    result.verdict = "pass" if result.score >= threshold else "fail"
    return result
