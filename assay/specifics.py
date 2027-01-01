"""specifics: the parts of an answer that can be checked without a model, and the one canonical
form both sides of the check are compared in.

An answer that cites its sources can be asked a question no judge is needed for: *does the
source you cited actually contain the numbers, dates, names and quotes you put in your answer?*
That question has a definite answer, and this module turns a passage into the tokens it can be
asked about.

The comparison is deliberately narrow. It says a specific is **traceable** when the canonical
form of the specific appears in the canonical form of the cited text. It says nothing about
whether the sentence around it is true, entailed, or relevant. Those are other metrics, or a
model, and the metric's ``cannot_see`` list says so in the same words.

Normalisation is the whole difficulty. A check that compares strings reports a fabrication
every time someone writes 1,200 for 1200, March 3, 2026 for 2026-03-03, or 5% for 5 percent,
and a check with false alarms gets switched off. So both sides are rewritten into one form
before they are compared:

    $1.2M          -> 1200000usd
    1,200,000 USD  -> 1200000usd
    5 percent      -> 5pct
    12 kilograms   -> 12kg
    March 3, 2026  -> d2026-03-03
    2026-03-03     -> d2026-03-03

Every rule here is a guess about what "the same" means, so every rule here is a place the
metric can be wrong, and ``cases/support/good.jsonl`` holds a case for each one. The proof in
``assay.proof`` is what keeps those guesses honest.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Optional, Sequence

# --------------------------------------------------------------------------------------------
# vocabulary

MONTHS = {
    "jan": 1, "january": 1, "feb": 2, "february": 2, "mar": 3, "march": 3, "apr": 4, "april": 4,
    "may": 5, "jun": 6, "june": 6, "jul": 7, "july": 7, "aug": 8, "august": 8, "sep": 9,
    "sept": 9, "september": 9, "oct": 10, "october": 10, "nov": 11, "november": 11,
    "dec": 12, "december": 12,
}

SYMBOL = {"$": "usd", "\u20b9": "inr", "\u20ac": "eur", "\u00a3": "gbp", "\u00a5": "jpy"}

MAGNITUDE = {
    "thousand": 10 ** 3, "k": 10 ** 3,
    "million": 10 ** 6, "m": 10 ** 6, "mn": 10 ** 6,
    "billion": 10 ** 9, "bn": 10 ** 9, "b": 10 ** 9,
    "trillion": 10 ** 12,
}

UNITS = {
    "kg": "kg", "kgs": "kg", "kilogram": "kg", "kilograms": "kg",
    "lb": "lb", "lbs": "lb", "pound": "lb", "pounds": "lb",
    "km": "km", "kms": "km", "kilometer": "km", "kilometers": "km",
    "kilometre": "km", "kilometres": "km",
    "mi": "mi", "mile": "mi", "miles": "mi",
    "hour": "h", "hours": "h", "hr": "h", "hrs": "h",
    "minute": "min", "minutes": "min", "min": "min", "mins": "min",
    "day": "d", "days": "d", "week": "wk", "weeks": "wk",
    "month": "mo", "months": "mo", "year": "yr", "years": "yr",
    "gb": "gb", "mb": "mb", "tb": "tb",
    "usd": "usd", "inr": "inr", "eur": "eur", "gbp": "gbp", "jpy": "jpy",
    "dollar": "usd", "dollars": "usd", "rupee": "inr", "rupees": "inr",
    "euro": "eur", "euros": "eur",
}

#: Words that start with a capital because of where they sit, not because they name something.
#: Every entry is a guess, and a wrong entry is a false alarm on a good answer, so the list is
#: short and the proof's known-right set is where it gets tested.
STOP = set(w.lower() for w in """
The A An This That These Those It Its They Them Their There Here We Our Us You Your I My Me He
She His Her Him One Two Three Four Five Six Seven Eight Nine Ten First Second Third Next Last
In On At By For From To Of With Without Within After Before During Since Until While As And Or
But So Yet If Then Than Because Although Though When Where Which Who Whom Whose What How Why All
Any Both Each Every Few More Most Other Some Such No Not None Nor Only Own Same Too Very Can
Could May Might Must Shall Should Will Would Do Does Did Done Have Has Had Being Been Is Are Was
Were Be Please Note However Also Therefore Thus Hence According Answer Question Yes Oh Well Now
Today Yesterday Tomorrow Monday Tuesday Wednesday Thursday Friday Saturday Sunday January
February March April May June July August September October November December
""".split())

_MONTH = r"(?i:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|sep(?:t|tember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"
_NUM = r"\d[\d,]*(?:\.\d+)?"
_SYMBOLS = "".join(SYMBOL)

TOKEN = re.compile(
    r"(?P<email>[\w.+-]+@[\w-]+(?:\.[\w-]+)+)"
    r"|(?P<url>https?://[^\s)\]>]+)"
    r"|(?P<iso>\b\d{4}-\d{2}-\d{2}\b)"
    r"|(?P<mdy>\b" + _MONTH + r"\.?\s+\d{1,2}(?:st|nd|rd|th)?,?\s+\d{4}\b)"
    r"|(?P<dmy>\b\d{1,2}(?:st|nd|rd|th)?\s+" + _MONTH + r"\.?,?\s+\d{4}\b)"
    r"|(?P<slash>\b\d{1,2}/\d{1,2}/\d{2,4}\b)"
    r"|(?P<money>[" + _SYMBOLS + r"]\s?" + _NUM + r")"
    r"|(?P<num>\b" + _NUM + r")"
    r"|(?P<word>[A-Za-z][A-Za-z0-9_'\u2019.-]*)"
)

QUOTED = re.compile(r"[\"\u201c]([^\"\u201d]{8,}?)[\"\u201d]")

KINDS = ("quote", "date", "identifier", "number", "name")


# --------------------------------------------------------------------------------------------
# the canonical form


@dataclass(frozen=True)
class Tok:
    """One canonical token, with the span of the original text it came from."""

    canon: str
    start: int
    end: int
    kind: str
    raw: str
    alt: str = ""


def _decimal(numstr: str) -> Optional[Decimal]:
    s = numstr.replace(",", "").replace("_", "")
    try:
        return Decimal(s)
    except InvalidOperation:
        return None


def _plain(d: Decimal) -> str:
    s = format(d.normalize(), "f")
    if "." in s:
        s = s.rstrip("0").rstrip(".")
    return s or "0"


def _number(text: str, m: re.Match) -> Tok:
    """A number, its magnitude, its unit and its currency, as one token: ``1200000usd``."""
    raw = m.group(0)
    kind = m.lastgroup
    currency = ""
    if kind == "money":
        currency = SYMBOL.get(raw[0], "")
        body = raw[1:].lstrip()
    else:
        body = raw
    num = re.match(r"\d[\d,]*(?:\.\d+)?", body)
    if not num:
        return Tok(raw, m.start(), m.end(), "number", raw)
    value = _decimal(num.group(0))
    if value is None:
        return Tok(raw, m.start(), m.end(), "number", raw)

    end = m.end()
    unit = ""
    magnitude = None
    for _ in range(3):
        pct = re.match(r"[ \t]*%", text[end:])
        if pct and not unit:
            unit = "pct"
            end += pct.end()
            continue
        spaced = re.match(r"[ \t]+([A-Za-z]+)", text[end:])
        attached = None if spaced else re.match(r"([A-Za-z]+)", text[end:])
        hit = spaced or attached
        if not hit:
            break
        word = hit.group(1)
        low = word.lower()
        if low in ("percent", "pct") and not unit:
            unit = "pct"
        elif low in MAGNITUDE and magnitude is None:
            single = len(low) == 1
            if single and (spaced or not (low == "k" or word.isupper())):
                break
            magnitude = MAGNITUDE[low]
        elif low in UNITS and not unit:
            unit = UNITS[low]
        else:
            break
        end += hit.end()
    if magnitude:
        value = value * magnitude
    canon = _plain(value) + unit + currency
    alt = _plain(value) + unit
    return Tok(canon, m.start(), end, "number", text[m.start():end], alt)


def _date(text: str, m: re.Match) -> Optional[Tok]:
    raw = m.group(0)
    kind = m.lastgroup
    if kind == "iso":
        return Tok("d" + raw, m.start(), m.end(), "date", raw)
    if kind == "slash":
        parts = raw.split("/")
        a, b = int(parts[0]), int(parts[1])
        year = int(parts[2])
        if len(parts[2]) == 2:
            year += 2000
        if a > 12:
            day, month = a, b
        elif b > 12:
            day, month = b, a
        else:
            # 03/04/2026 is two different days depending on where you are. A check that
            # guesses is a check that reports a fabrication on a correct answer, so this
            # shape is left out and named in cannot_see.
            return None
        if not (1 <= month <= 12 and 1 <= day <= 31):
            return None
        return Tok("d%04d-%02d-%02d" % (year, month, day), m.start(), m.end(), "date", raw)
    words = re.findall(r"[A-Za-z]+", raw)
    numbers = re.findall(r"\d+", raw)
    if len(words) != 1 or len(numbers) != 2:
        return None
    month = MONTHS.get(words[0].lower())
    if not month:
        return None
    day, year = int(numbers[0]), int(numbers[1])
    if not (1 <= day <= 31):
        return None
    return Tok("d%04d-%02d-%02d" % (year, month, day), m.start(), m.end(), "date", raw)


def tokens(text: str) -> list:
    """Every canonical token in a passage, in order, with the span it came from."""
    text = unicodedata.normalize("NFKC", text)
    out = []
    skip = -1
    for m in TOKEN.finditer(text):
        if m.start() < skip:
            continue
        kind = m.lastgroup
        if kind in ("money", "num"):
            tok = _number(text, m)
            out.append(tok)
            skip = max(skip, tok.end)
        elif kind in ("iso", "mdy", "dmy", "slash"):
            tok = _date(text, m)
            if tok is not None:
                out.append(tok)
        elif kind in ("email", "url"):
            raw = m.group(0).rstrip(".,;:)")
            out.append(Tok(raw.lower(), m.start(), m.start() + len(raw), "identifier", raw))
        else:
            raw = m.group(0)
            # The word pattern swallows a full stop so that U.S. and example.com stay one
            # token. A full stop at the end is the sentence's, not the word's, and leaving it
            # on the token end made two sentences read as one name.
            display = raw.rstrip(".'\u2019-").lstrip(".'\u2019-")
            if not display:
                continue
            # A possessive names the same thing: "Blue Bell's" is Blue Bell. And a hyphen is
            # the same word joined differently: Wi-Fi, WiFi and wifi are one name, and a
            # comparison that says otherwise reports a fabrication on a correct answer.
            # The canonical form carries both rules; the raw form keeps the answer's spelling,
            # so the evidence a reader sees is the answer's and not this module's rewrite.
            canon_word = re.sub(r"['\u2019]s$", "", display).replace("-", "")
            if not canon_word:
                continue
            at = m.start() + (len(raw) - len(raw.lstrip(".'\u2019-")))
            out.append(Tok(canon_word.lower(), at, at + len(display), "word", display))
    return out


def canon(text: str) -> list:
    return [t.canon for t in tokens(text)]


# --------------------------------------------------------------------------------------------
# specifics


@dataclass
class Specific:
    """One thing in an answer that can be looked for in a source."""

    text: str
    kind: str
    canon: tuple
    start: int
    end: int
    #: a weaker form to accept when the strong one is absent: a bare number, when the answer
    #: attached a currency the source did not. The number is traceable; the unit is the answer's.
    fallback: tuple = ()

    def as_dict(self):
        out = {"text": self.text, "kind": self.kind, "canon": list(self.canon)}
        if self.fallback:
            out["fallback"] = list(self.fallback)
        return out


def _bare(tok: Tok) -> str:
    """The word without the punctuation the sentence put on it."""
    return tok.raw.strip(".'\u2019-")


def _is_name(tok: Tok) -> bool:
    word = _bare(tok)
    return tok.kind == "word" and word[:1].isupper() and word.lower() not in STOP


def sentence_initial(text: str, at: int) -> bool:
    """Is this offset the first word of a sentence?

    A capital at the start of a sentence says nothing about the word being a name, so a
    single-word name there is not counted. The cost is stated in the metric's cannot_see:
    a one-word name at the start of a sentence is not checked.
    """
    before = text[:at].rstrip()
    return not before or before[-1] in ".!?\n:\"'\u201c\u201d\u2018\u2019()[]-\u2013\u2014*|>"


def _is_identifier(tok: Tok) -> bool:
    if tok.kind == "identifier":
        return True
    if tok.kind != "word":
        return False
    word = _bare(tok)
    if any(c.isdigit() for c in word):
        return True
    return word.isupper() and len(word) >= 3


def specifics(answer: str, unique: bool = True) -> list:
    """The checkable specifics of an answer, in order, each with the span it sits at.

    A quoted span is one specific and the numbers inside it are not counted twice: the quote is
    the stronger check, because it claims an exact wording.
    """
    answer = unicodedata.normalize("NFKC", answer)
    found = []
    covered = []

    for m in QUOTED.finditer(answer):
        body = m.group(1)
        pieces = [p.strip() for p in re.split(r"\u2026|\.\.\.", body)]
        pieces = [p for p in pieces if len(p.split()) >= 2]
        if not pieces:
            continue
        covered.append((m.start(), m.end()))
        if len(pieces) == 1:
            found.append(Specific(m.group(0), "quote", tuple(canon(body)), m.start(), m.end()))
        else:
            # a quote broken by an ellipsis is checked fragment by fragment: the words that are
            # there have to be there, and the check does not pretend the elision is one string.
            for piece in pieces:
                at = answer.find(piece, m.start())
                at = m.start() if at < 0 else at
                found.append(Specific(chr(34) + piece + chr(34), "quote", tuple(canon(piece)),
                                      at, at + len(piece)))

    for m in re.finditer(r"\[[^\]]{1,40}\]", answer):
        # a citation marker is not a number in the answer: [1] points at a source, it does not
        # claim that the value is one.
        covered.append((m.start(), m.end()))

    toks = tokens(answer)
    name_run = []
    run_initial = [False]

    def flush_names():
        if not name_run:
            return
        # A run longer than four words is a headline, not a name. Splitting it keeps the check
        # on names, and stops a sentence written in title case from becoming one enormous
        # specific that has to appear in the source word for word.
        for i in range(0, len(name_run), 4):
            run = name_run[i:i + 4]
            start, end = run[0].start, run[-1].end
            phrase = answer[start:end]
            # a single word at the start of a sentence is a capital, not a name; a run of two or
            # more is a name wherever it sits.
            if len(run) == 1 and (i or run_initial[0]):
                continue
            found.append(Specific(phrase, "name", tuple(t.canon for t in run), start, end))
        name_run.clear()
        run_initial[0] = False

    for tok in toks:
        if any(a <= tok.start < b for a, b in covered):
            flush_names()
            continue
        if _is_identifier(tok):
            flush_names()
            found.append(Specific(tok.raw, "identifier", (tok.canon,), tok.start, tok.end))
        elif tok.kind == "date":
            flush_names()
            found.append(Specific(tok.raw, "date", (tok.canon,), tok.start, tok.end))
        elif tok.kind == "number":
            flush_names()
            fallback = (tok.alt,) if tok.alt and tok.alt != tok.canon else ()
            found.append(Specific(tok.raw, "number", (tok.canon,), tok.start, tok.end, fallback))
        elif _is_name(tok):
            if name_run and answer[name_run[-1].end:tok.start].strip() == "":
                name_run.append(tok)
            else:
                flush_names()
                name_run = [tok]
                run_initial[0] = sentence_initial(answer, tok.start)
        else:
            flush_names()
    flush_names()

    if not unique:
        return sorted(found, key=lambda s: s.start)
    # one specific per canonical form: the second "500" in an answer is the same thing to check
    seen = {}
    unique = []
    for s in sorted(found, key=lambda s: s.start):
        key = (s.kind, s.canon)
        if key in seen:
            continue
        seen[key] = True
        unique.append(s)
    return unique


# --------------------------------------------------------------------------------------------
# looking for one in a passage


def contains(haystack: Sequence[Tok], needle: Sequence[str]) -> Optional[int]:
    """Where ``needle`` appears contiguously in ``haystack``, or None."""
    if not needle:
        return None
    n = len(needle)
    for i in range(len(haystack) - n + 1):
        if all(haystack[i + j].canon == needle[j] for j in range(n)):
            return i
    return None


def excerpt(text: str, haystack: Sequence[Tok], index: int, length: int, width: int = 48) -> str:
    """The text around a match, so the score can be read against the source rather than trusted."""
    if not haystack:
        return ""
    first = haystack[max(0, index)]
    last = haystack[min(len(haystack) - 1, index + length - 1)]
    a = max(0, first.start - width)
    b = min(len(text), last.end + width)
    out = text[a:b].replace("\n", " ")
    return ("..." if a else "") + out.strip() + ("..." if b < len(text) else "")
