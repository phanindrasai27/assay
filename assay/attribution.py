"""attribution: where a claim sits, and what it points at.

Two metrics in this package need the same three facts about an answer - which sentence a
specific is in, whether that sentence carries a citation, and which source the citation
resolves to - and a third metric will need them too. They live here once, so a metric is its
definition and its case sets, not another copy of the sentence splitter.
"""
from __future__ import annotations

import re
from typing import Optional

SENT = re.compile(r"[^.!?\n]+[.!?]*")
CITE = re.compile(r"\[([^\]]{1,40})\]")


def sentences(text: str) -> list:
    """(start, end, text) for each sentence, with offsets into the answer."""
    return [(m.start(), m.end(), m.group(0)) for m in SENT.finditer(text)]


def sentence_at(text: str, at: int):
    """The sentence containing an offset, as (start, end)."""
    for a, b, _ in sentences(text):
        if a <= at < b:
            return a, b
    return 0, len(text)


def cited(sentence: str, sources) -> list:
    """The sources a sentence points at: by 1-based position, or by a source's own id.

    A marker that resolves to nothing is not a citation, and it is not silently dropped
    either: ``unresolved`` returns it so a metric can count it.
    """
    found, _ = resolve(sentence, sources)
    return found


def unresolved(sentence: str, sources) -> list:
    """The markers in a sentence that point at no source."""
    _, missing = resolve(sentence, sources)
    return missing


def resolve(sentence: str, sources):
    found, missing, seen = [], [], set()
    for marker in CITE.finditer(sentence):
        for part in re.split(r"[,;\s]+", marker.group(1).strip()):
            if not part:
                continue
            hit = None
            if part.isdigit():
                i = int(part) - 1
                if 0 <= i < len(sources):
                    hit = sources[i]
            else:
                for s in sources:
                    if s.id.lower() == part.lower():
                        hit = s
                        break
            if hit is None:
                missing.append(part)
            elif hit.id not in seen:
                seen.add(hit.id)
                found.append(hit)
    return found, missing
