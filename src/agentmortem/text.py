"""Text normalisation and lexical matching.

Everything here is deterministic and dependency-free, so ragtriage can run
offline, in CI, and on any language that uses Latin script.
"""

from __future__ import annotations

import re
import unicodedata
from functools import lru_cache

_THOUSANDS = re.compile(r"(?<=\d)[,  ](?=\d{3}\b)")
_TOKEN = re.compile(r"\d+(?:\.\d+)?|[^\W\d_]+")
_NUMBER = re.compile(r"^\d+(?:\.\d+)?$")

STOPWORDS = frozenset(
    """
    a about above after again against all am an and any are as at be because been
    before being below between both but by can could did do does doing down during
    each few for from further had has have having he her here hers herself him
    himself his how i if in into is it its itself just me more most my myself no
    nor not of off on once only or other our ours ourselves out over own same she
    should so some such than that the their theirs them themselves then there these
    they this those through to too under until up very was we were what when where
    which while who whom why will with would you your yours yourself yourselves
    yes yeah ok okay also may might must shall s t can't cannot don't
    """.split()
)

REFUSAL_PATTERNS = re.compile(
    r"(i (do not|don't|cannot|can't|couldn't|could not) (know|find|answer|determine|tell)"
    r"|(is|are|was|were) not (mentioned|provided|specified|stated|available|included|covered)"
    r"|(does|do) not (mention|provide|specify|state|contain|include|cover|say)"
    r"|doesn't (mention|provide|specify|state|contain|include|cover|say)"
    r"|no (information|mention|details?) (about|on|regarding|is|was)"
    r"|not enough (information|context)"
    r"|unable to (answer|find|determine)"
    r"|insufficient (information|context))",
    re.IGNORECASE,
)


def fold(text: str) -> str:
    """Lower-case, strip accents and normalise digits so 'İstanbul' == 'istanbul'."""
    if text.isascii():
        return _THOUSANDS.sub("", text.lower())
    text = unicodedata.normalize("NFKD", text)
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = text.lower().replace("ı", "i").replace("ß", "ss")
    return _THOUSANDS.sub("", text)


def _stem(token: str) -> str:
    """A deliberately light suffix stripper: 'refunded' -> 'refund', 'days' -> 'day'."""
    if len(token) < 4 or _NUMBER.match(token):
        return token
    for suffix, repl in (("ies", "y"), ("ing", ""), ("ed", ""), ("es", ""), ("s", "")):
        if suffix == "s" and token.endswith("ss"):
            continue
        if token.endswith(suffix) and len(token) - len(suffix) >= 3:
            token = token[: -len(suffix)] + repl
            break
    if len(token) >= 4 and token.endswith("e"):
        token = token[:-1]
    return token


@lru_cache(maxsize=65536)
def tokens(text: str) -> tuple[str, ...]:
    """All normalised tokens of ``text``, in order."""
    return tuple(_stem(t) for t in _TOKEN.findall(fold(text)))


def content_tokens(text: str) -> tuple[str, ...]:
    """Tokens that carry meaning: everything except stopwords."""
    return tuple(t for t in tokens(text) if t not in STOPWORDS)


def is_number(token: str) -> bool:
    return bool(_NUMBER.match(token))


def _canon(number: str) -> str:
    """'89.90' -> '89.9', '2.0' -> '2', so formatting differences do not count as different numbers."""
    if "." in number:
        number = number.rstrip("0").rstrip(".")
    return number or "0"


_DIGITS = re.compile(r"\d+(?:\.\d+)?")


def numbers(text: str) -> frozenset[str]:
    """Every number in ``text``, canonicalised ('1,200' -> '1200', '89.90' -> '89.9')."""
    return frozenset(_canon(n) for n in _DIGITS.findall(_THOUSANDS.sub("", text)))


def is_informative(text: str | None) -> bool:
    """True when ``text`` has enough substance to be located inside a document.

    "Yes", "No" or "It depends" cannot be searched for; "14 days" or
    "Frankfurt" can.
    """
    return bool(text and content_tokens(text))


def coverage(needle: str, haystack: str) -> float:
    """Share of ``needle``'s content tokens that appear in ``haystack`` (0..1).

    Numbers are treated strictly: if any number in the needle is missing from
    the haystack, coverage is capped at 0.5, because "60" is not "600".
    """
    wanted = set(content_tokens(needle))
    if not wanted:
        return 0.0
    present = set(tokens(haystack))
    score = len(wanted & present) / len(wanted)
    needed = numbers(needle)
    if needed and not needed <= numbers(haystack):
        score = min(score, 0.5)
    return score


def unsupported_numbers(answer: str, context: str) -> list[str]:
    """Numbers stated in ``answer`` that never appear in ``context``."""
    available = numbers(context)
    return sorted(n for n in numbers(answer) if n not in available)


def is_refusal(answer: str) -> bool:
    """Heuristic: did the model decline to answer?"""
    return not answer.strip() or bool(REFUSAL_PATTERNS.search(answer))


def polarity(text: str) -> str | None:
    """'yes' / 'no' when an answer opens with an explicit yes or no."""
    head = tokens(text)[:1]
    if head and head[0] in {"yes", "yeah", "correct", "true"}:
        return "yes"
    if head and head[0] in {"no", "nope", "false"}:
        return "no"
    return None
