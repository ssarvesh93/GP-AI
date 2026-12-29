"""Finds measurements spoken aloud, such as "oxygen is 94 percent" or "BP one thirty by eighty".

Only a present reading counts. Questions, targets, earlier values and other people's values are left out, and so is
anything outside the possible range: a missed value costs a few seconds of typing, a wrong one misleads.
"""
import re
from typing import NamedTuple

from ..schemas import VITALS


class Reading(NamedTuple):
    vital: str
    value: float
    quote: str
    end: int  # where it ends in the text that was searched


_UNITS = {w: i for i, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen "
                                     "seventeen eighteen nineteen".split())}
_TENS = {w: (i + 2) * 10 for i, w in enumerate("twenty thirty forty fifty sixty seventy eighty ninety".split())}
_WORD = "|".join([*sorted(_UNITS, key=len, reverse=True), *_TENS, "hundred"])
_RUN = re.compile(rf"\b(?:{_WORD})(?:(?:[\s-]+(?:and[\s-]+)?)(?:{_WORD}))*(?:\s+point(?:\s+(?:{'|'.join(_UNITS)}))+)?\b", re.I)


def _whole(words: list[str]) -> str:
    """"one hundred thirty" and the spoken short form "one thirty" are both 130. "nine eight" is 98."""
    if len(words) > 1 and all(w in _UNITS and _UNITS[w] < 10 for w in words):
        return "".join(str(_UNITS[w]) for w in words)
    total = current = 0
    for i, w in enumerate(words):
        if w == "hundred":
            current = (current or 1) * 100
        elif w in _TENS:
            current = current * 100 + _TENS[w] if 0 < current < 10 else current + _TENS[w]
        elif i and words[i - 1] in _UNITS:  # "one ten" is 110
            current = current * 100 + _UNITS[w]
        else:
            current += _UNITS[w]
    return str(total + current)


def digits(text: str) -> str:
    """Writes spoken numbers as digits. Everything else stays as it was."""
    def sub(m):
        whole, _, part = m.group(0).lower().partition("point")
        words = [w for w in re.split(r"[\s-]+", whole) if w and w != "and"]
        return _whole(words) + ("." + "".join(str(_UNITS[w]) for w in part.split()) if part.strip() else "")
    return _RUN.sub(sub, text)


_N = r"(\d{1,4}(?:\.\d{1,2})?)(?![\d.]*\d)"
# Words that may stand between the name of a measurement and its value.
_FILL = (r"(?:[\s,:=-]+(?:is|was|at|of|it|its|it's|that's|reading|readings|level|levels|rate|value|saturation|shows?|showing|says?|now|right|"
         r"currently|today|around|about|approximately|roughly|only|just|still|comes?|coming|came|out|to|as|the|your|his|her|patient's|"
         r"measured|recorded|checked|found|be|on|here|also|okay|ok|sir|ma'am|madam|percent))*[\s,:=-]*")
_PULSE_OX = r"pulse[\s-]*ox(?:imeter|imetry|ygen)?"
PATTERNS = [
    ("spo2", rf"\b(?:{_PULSE_OX}|oxygen(?: saturation| level)?|sp\s?o\s?2|s p o 2|o2(?: sats?| saturation)?|sats?|saturation){_FILL}{_N}(?!\s*(?:lit|l\b|days?|minutes?))"),
    ("spo2", rf"{_N}\s*(?:%|percent)\s*(?:of\s+)?(?:oxygen|saturation|sp\s?o\s?2)\b"),
    ("temperature", rf"\b(?:temperature|temp){_FILL}{_N}"),
    ("resp_rate", rf"\b(?:respiratory rate|respiration(?: rate)?|resp rate|breathing rate|breath rate|rr){_FILL}{_N}(?!\s*(?:/|by\b|over\b))"),
    ("pulse", rf"\b(?:pulse(?! ?ox)(?: rate)?|heart ?rate|heart ?beat|hr){_FILL}{_N}(?!\s*(?:/|by\b|over\b|%|percent|days?|minutes?))"),
    ("pulse", rf"{_N}\s*beats\s*(?:per|a|/)\s*min"),
    ("weight", rf"\b(?:weight|weighs?|weighing){_FILL}{_N}(?=\s*(?:kg|kgs|kilos?|kilograms?)\b)"),
    ("glucose", rf"\b(?:(?:random |fasting |blood )*(?:sugar|glucose)|rbs|fbs|grbs|glucometer){_FILL}{_N}(?!\s*(?:mg\b(?!\s*(?:/|per))|tablets?|spoons?|grams?|g\b|mmol|days?))"),
]
_BP = re.compile(rf"\b(?:blood pressure|b\.?\s?p\.?|pressure){_FILL}(\d{{2,3}})\s*(?:/|by|over|on|upon)\s*(\d{{2,3}})\b", re.I)
_NAMED = re.compile(rf"\b(?:{_PULSE_OX}|oxygen|sp\s?o\s?2|saturation|sats?|temperature|temp|respiratory rate|breathing rate|pulse|heart ?rate|"
                    r"blood pressure|b\.?p\.?|pressure|weight|weigh|sugar|glucose)\b", re.I)
_ANSWER = re.compile(rf"^\W*(?:(?:it|it's|that|that's|is|yes|okay|ok|sir|doctor|now|showing|shows|around|about|reading)\W+)*\d[\d./]*\s*(?:(?:by|over|on|upon|/)\s*\d+)?"
                     r"\s*(?:%|percent|degrees?|fahrenheit|celsius|kg|kilos?|kilograms?|beats|per|a|min(?:ute)?|mmhg|\s)*[.!]?\s*$", re.I)
_NOT_NOW = re.compile(
    r"\b(?:yesterday|last|previous(?:ly)?|earlier|before|ago|at home|had|used to|usually|normally|normal is|normal range|should|target|goal|"
    r"aim|if|when|until|unless|whenever|once it|goes|gets?|drops?|crosse[sd]|keep|below|under|above|over (?!\d)|less than|more than|greater than|"
    r"at least|maximum|minimum|highest|lowest|up to|between|for \w+ days|since|night|morning|evening|lost|gained|gain|loss|reduce[ds]?|increase[ds]?|"
    r"mother|father|brother|sister|wife|husband|son|daughter|everyone|not|isn't|wasn't|never|machine is wrong|error)\b", re.I)


def _sentences(text: str):
    """Sentences with their place in the text. A decimal point does not end one."""
    for m in re.finditer(r"(?:[^.?!\n]|(?<=\d)\.(?=\d)|(?<=\bb)\.(?=\s?p)|(?<=\bb\.p)\.)+[.?!]*", text, re.I):
        if m.group(0).strip():
            yield m.group(0), m.start()


def _plausible(vital: str, value: float, around: str) -> float | None:
    if vital == "temperature":
        fahrenheit = re.search(r"fahrenheit|°\s*f\b|\bf\b", around, re.I)
        if fahrenheit or 90 <= value <= 113:
            value = round((value - 32) * 5 / 9, 1)
        return value if 30 <= value <= 44 else None
    if vital == "spo2" and value < 50:
        return None  # "oxygen 2 litres" and misheard words
    _, low, high = VITALS[vital]
    return value if low <= value <= high else None


def find(text: str) -> list[Reading]:
    text = digits(text)
    out: list[Reading] = []
    asked = ""  # a question that names a measurement, whose answer may be the next sentence
    for sentence, start in _sentences(text):
        question, before = sentence.rstrip().endswith("?"), ""
        if question:
            asked = sentence if _NAMED.search(sentence) and not re.search(r"\d", sentence) else ""
            continue
        if asked and _ANSWER.match(sentence):
            name = [m.group(0) for m in _NAMED.finditer(asked)][-1]
            before = name + " "
        asked = ""
        if _NOT_NOW.search(sentence):
            continue
        whole = before + sentence.strip()
        quote = ((before and "Answer to a question about " + before.strip() + ": ") + sentence.strip())[:300]
        shift = start + len(sentence) - len(sentence.lstrip()) - len(before)
        for m in _BP.finditer(whole):
            top, bottom = float(m[1]), float(m[2])
            if top > bottom and _plausible("systolic", top, "") and _plausible("diastolic", bottom, ""):
                out += [Reading("systolic", top, quote, shift + m.end()), Reading("diastolic", bottom, quote, shift + m.end())]
        for vital, pattern in PATTERNS:
            for m in re.finditer(pattern, whole, re.I):
                value = _plausible(vital, float(m[1]), whole[m.end():m.end() + 25])
                if value is not None:
                    out.append(Reading(vital, value, quote, shift + m.end()))
    return out


def new_readings(earlier: str, latest: str) -> dict[str, Reading]:
    """The readings completed by the latest piece of speech. A reading can start in the piece before: "Oxygen is" ... "94"."""
    earlier = digits(earlier)
    joined = f"{earlier.rstrip()} {latest}" if earlier.strip() else latest
    edge = len(digits(earlier.rstrip())) if earlier.strip() else 0
    return {r.vital: r for r in sorted(find(joined), key=lambda r: r.end) if r.end > edge}


def confirmed_by(quote: str, value: float, transcript: str) -> bool:
    """True if an AI quoted words that were really said, that contain this number, and that are not about another time."""
    flat = lambda t: re.sub(r"[^a-z0-9.]+", " ", digits(t).lower()).strip(" .")  # noqa: E731
    q = flat(quote)
    numbers = {float(n) for n in re.findall(r"\d+(?:\.\d+)?", q)}
    return bool(q) and q in flat(transcript) and value in numbers and not quote.rstrip().endswith("?") and not _NOT_NOW.search(quote)
