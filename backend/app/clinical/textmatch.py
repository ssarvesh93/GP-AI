"""Finds clinical terms in free text while respecting simple negation.

Deliberately cautious: negation covers only the clause it appears in, so an unclear
sentence raises a prompt for the doctor rather than hiding one.
"""
import re

_SPLIT = re.compile(r"[.;,\n]|\b(?:and|but|however|with|although|then|now)\b", re.I)
_NEGATION = re.compile(r"\b(?:no|not|nil|denies|denied|without|never|absent|negative for|h/o no)\b", re.I)


def clauses(text: str) -> list[str]:
    return [c.strip() for c in _SPLIT.split(text or "") if c.strip()]


def affirmed(text: str, pattern: str) -> str | None:
    """Return the matched words if the term appears in a clause without a negation before it."""
    rx = re.compile(pattern, re.I)
    for clause in clauses(text):
        for m in rx.finditer(clause):
            if not _NEGATION.search(clause[:m.start()]):
                return m.group(0).lower()
    return None


def mentioned(text: str, pattern: str) -> bool:
    """True if the topic was addressed at all, including as a negative."""
    return re.search(pattern, text or "", re.I) is not None
