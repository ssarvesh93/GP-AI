"""Medicines the doctor said, turned into prescription lines for the doctor to check and save.

An AI finds them. The checks here keep out what was not really said: every line must quote the conversation, and an amount that is
not in the quoted words is left empty and named, so that the doctor fills it in. Nothing here writes to the prescription.
"""
import re
from difflib import SequenceMatcher

from ..db import new_id
from .drugs import get_source
from .spoken import digits

FIELDS = ("strength", "dose", "route", "frequency", "duration", "instructions")
LIMITS = {"drug": 200, "route": 40, "instructions": 300}
# Words that make it worth asking the AI again. Without them, no credit is used.
_CUES = re.compile(r"\b(?:tab(?:let)?s?|cap(?:sule)?s?|syrup|drops?|injections?|inhalers?|puffs?|ointment|cream|gel|lotion|sachets?|spoons?|suppositor\w+|"
                   r"nebuli[sz]\w*|insulin|antibiotics?|pain ?killers?|medicines?|medications?|dos(?:e|es|age)|prescri\w+|m\.?g\.?|milligrams?|m\.?l\.?|"
                   r"micrograms?|mcg|once|twice|thrice|times (?:a|per) day|(?:before|after|with) (?:food|meals?|eating)|bed ?time|od|bd|tds|qid|sos)\b", re.I)


def worth_asking(text: str) -> bool:
    return bool(_CUES.search(text) or get_source().find(text))


def _flat(text: str) -> str:
    return re.sub(r"[^a-z0-9.]+", " ", digits(text).lower().replace(",", "")).replace(". ", " ").strip(" .")


def _numbers(text: str) -> set[float]:
    text = re.sub(r"(?<=\d)(?=[a-z])", " ", _flat(text))
    return {float(n) for n in re.findall(r"\d+(?:\.\d+)?", text)}


def _was_said(field: str, value: str, quote: str) -> bool:
    numbers = _numbers(value)
    if field == "frequency":  # "morning and night" may rightly become "Twice daily", so only figures are compared
        value = re.sub(r"(?<=\d)\s*-\s*(?=\d)", "", value)  # 1-0-1
        numbers = {float(n) for n in re.findall(r"\d+(?:\.\d+)?", value)}
    said = _numbers(quote)
    if re.search(r"\b(?:an?|one)\b", quote, re.I):
        said.add(1.0)  # "for a week"
    return numbers <= said


def _name_was_said(drug: str, quote: str) -> bool:
    known, words = get_source().find(drug), re.findall(r"[a-z0-9]+", quote.lower())
    if known and (said := get_source().find(quote)) and said["name"] == known["name"]:
        return True
    parts = [w for w in re.findall(r"[a-z]+", drug.lower()) if len(w) > 3] or [drug.lower()]
    return any(SequenceMatcher(None, p, w).ratio() >= 0.75 for p in parts for w in words)


def checked(found: list[dict], transcript: str) -> list[dict]:
    """The AI's lines that hold up against the conversation. `check` names what the doctor should look at first."""
    flat, out = _flat(transcript), []
    for m in found:
        quotes = [q.strip() for q in m["quotes"] if _flat(q) and _flat(q) in flat]
        if not m["drug"].strip() or not quotes:
            continue
        quote, line, check = " … ".join(quotes), {"drug": m["drug"].strip()[:200]}, []
        if not m["name_is_clear"] or not _name_was_said(m["drug"], quote):
            check.append("drug")
        for f in FIELDS:
            value = m[f].strip()[:LIMITS.get(f, 60)]
            if value and not _was_said(f, value, quote):
                value = ""
                check.append(f)
            line[f] = value
        out.append(line | {"quote": quote[:600], "check": check, "withdrawn": m["withdrawn"]})
    return out


def same_drug(a: str, b: str) -> bool:
    x, y = get_source().find(a), get_source().find(b)
    if x and y:
        return x["name"] == y["name"]
    a, b = (re.sub(r"[^a-z0-9 ]", "", t.lower()).strip() for t in (a, b))
    return a == b or (not (x or y) and SequenceMatcher(None, a, b).ratio() >= 0.88)


def _adds(line: dict, saved: dict) -> bool:
    """True if something was said that the saved line does not have. What was not said does not count."""
    return any(line[f] and line[f].lower() != (saved.get(f) or "").lower() for f in FIELDS)


def merge(items: list[dict], found: list[dict], orders: list[dict]) -> list[dict]:
    """Brings the waiting lines up to date. What the doctor saved or dismissed is offered again only when something else is said about it."""
    items = [dict(i) for i in items]
    for line in found:
        withdrawn = line.pop("withdrawn")
        mine = [i for i in items if same_drug(i["drug"], line["drug"])]
        waiting = next((i for i in mine if i["state"] == "waiting"), None)
        if withdrawn:
            if waiting:
                items.remove(waiting)
            continue
        if waiting:
            if any(waiting.get(k) != v for k, v in line.items()):
                waiting |= line
                waiting["rev"] += 1
            continue
        decided = mine[-1] if mine else None
        if decided and not _adds(line, decided):
            continue
        order = next((o for o in orders if same_drug(o["drug"], line["drug"])), None)
        if order and not _adds(line, order):
            continue
        items.append({"id": new_id(), "rev": 1, "state": "waiting", **line})
    return items


# --- For the built-in demonstration, which has no AI -----------------------------------------------------------

_GIVEN = re.compile(r"\b(?:take|taking now|start|give|giving|prescrib\w+|continue|apply|use|put|have)\b|\b(?:tab(?:let)?|cap(?:sule)?|syrup)\b.*\d|\d+\s*m[gl]\b.*\b(?:daily|times|twice|once|days?)\b", re.I)
_NOT = re.compile(r"\b(?:stop|avoid|don't|do not|not|never|allerg\w+|yesterday|last|already|was|were|used to|had|took|taken|been|i take|i am taking|i'm taking|my)\b|\?\s*$", re.I)
_HOW_OFTEN = [(r"\b(?:three times|thrice|tds|3 times)\b", "Three times daily"), (r"\b(?:four times|qid|4 times)\b", "Four times daily"),
              (r"\b(?:twice|two times|2 times|bd|morning and (?:night|evening))\b", "Twice daily"), (r"\b(?:once a week|weekly)\b", "Once weekly"),
              (r"\b(?:bed ?time|at night)\b", "At bedtime"), (r"\b(?:once|one time|od|daily|every day)\b", "Once daily"), (r"\b(?:when needed|if needed|sos)\b", "When needed")]


def without_ai(transcript: str) -> list[dict]:
    out = []
    for s in re.split(r"(?<=[.?!])\s+|\n", transcript):
        text, drug = digits(s), get_source().find(s)
        if not drug or _NOT.search(s) or not _GIVEN.search(text):
            continue
        get = lambda p: m.group(0).strip() if (m := re.search(p, text, re.I)) else ""  # noqa: E731, B023
        out.append({"drug": drug["name"].capitalize(), "strength": get(r"\b\d+(?:\.\d+)?\s*(?:mg|mcg|g|milligrams?)\b"),
                    "dose": get(r"\b(?:\d+|half|an?)\s*(?:tablets?|capsules?|puffs?|drops?|ml|spoons?)\b"), "route": "",
                    "frequency": next((v for p, v in _HOW_OFTEN if re.search(p, text, re.I)), ""),
                    "duration": get(r"\b\d+\s*(?:days?|weeks?|months?)\b"), "instructions": get(r"\b(?:before|after|with) (?:food|meals?|breakfast|dinner)\b").capitalize(),
                    "quotes": [s.strip()], "name_is_clear": True, "withdrawn": False})
    return out
