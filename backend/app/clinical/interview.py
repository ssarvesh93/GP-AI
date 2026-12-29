"""What GP-AI must find out when the doctor lets it ask the patient until the history is complete.

The doctor chooses the topics once. The AI words each next question from the answers so far, but this file decides
which topics are settled, so that asking always ends and nothing counts as known without words to show for it.
The topics and fixed questions are a draft that the clinical lead has to approve.
"""
import re
from typing import NamedTuple


class Topic(NamedTuple):
    key: str
    label: str
    needed: str  # for the AI: when this topic is complete
    fixed: tuple[str, ...]  # asked when the AI cannot help
    most: int  # questions on this topic before it is left to the doctor
    always: bool = True  # False: the AI may decide that this complaint does not need it


TOPICS = (
    Topic("main", "Main problem", "The problem that brought the patient, in their own words.",
          ("What is the main problem that brings you here today?",), 2),
    Topic("duration", "When it started", "When the main problem started, or for how long it has been there.",
          ("When did this problem start?",), 2),
    Topic("course", "How it has changed", "Whether it began suddenly or slowly, and whether it is better, worse or the same.",
          ("Is it getting better, getting worse or staying the same?",), 2),
    Topic("severity", "How bad it is", "How severe it is, with a number where the complaint has one, and what it stops the patient from doing.",
          ("How much does this affect your daily work, eating or sleep?",), 3),
    Topic("symptoms", "Details and other symptoms", "The details that matter for this complaint and the symptoms that usually go with it.",
          ("Have you noticed anything else along with this problem?", "Does anything make it better or worse?"), 6),
    Topic("warning", "Warning signs", "The two to four warning signs that would make this complaint urgent, each asked about by name.",
          ("Do you have any chest pain?", "Do you have any trouble breathing?", "Have you fainted or felt confused?",
           "Have you had any unusual bleeding?"), 5),
    Topic("past", "Past and long-term illness", "Long-term illness, and earlier serious illness or operations.",
          ("Do you have any long-term illness, such as diabetes, high blood pressure or asthma?",
           "Have you had any operation or serious illness before?"), 3),
    Topic("medicines", "Medicines", "What the patient takes regularly, and what they took for this problem and whether it helped.",
          ("Which medicines do you take now, including anything you took for this problem?",), 3),
    Topic("allergies", "Allergies", "Whether any medicine or food has caused a reaction, and which one.",
          ("Has any medicine or food ever given you a reaction, such as a rash or swelling?",), 2),
    Topic("pregnancy", "Pregnancy", "Whether the patient could be pregnant, and the date of the last period.",
          ("Could you be pregnant?", "When was your last period?"), 2, False),
    Topic("exposure", "Travel, contact and habits", "Travel, contact with ill people, food or water, work, tobacco and alcohol, as far as they matter here.",
          ("Has anyone around you had a similar illness?", "Have you travelled in the last month?", "Do you use tobacco or drink alcohol?"), 3, False),
)
BY_KEY = {t.key: t for t in TOPICS}
MOST = 25  # questions in one go, whatever the AI thinks is missing
STATUS = "draft, not clinically approved"


def topics_for(age: float | None, sex: str) -> list[Topic]:
    return [t for t in TOPICS if t.key != "pregnancy" or (sex != "male" and (age is None or 11 <= age <= 55))]


def words(text: str) -> str:
    return " " + " ".join(re.findall(r"\w+", text.lower())) + " "


def said(quote: str, record: str) -> bool:
    """The quote really is in what was recorded or answered."""
    q = words(quote)
    return (len(q) >= 6 or bool(re.search(r"\d", q))) and q in words(record)


class Asked(NamedTuple):
    topic: str
    text: str
    status: str  # unanswered | answered | negative | unknown | declined | rejected
    answer: str
    now: bool  # asked since the doctor last allowed it


def as_said(a: Asked) -> str:
    """An answer as evidence. "No" and "yes" mean something only together with the question."""
    return f"No. {a.text}" if a.status == "negative" else f"{a.text} {a.answer}"


def _fixed(t: Topic, asked: list[Asked], extra: tuple[str, ...] = ()) -> str | None:
    """The next prepared question on a topic, or None when all were asked or enough was asked."""
    seen = {words(a.text) for a in asked}
    if sum(a.topic == t.key and a.status not in ("unanswered", "rejected") for a in asked) >= max(len(t.fixed), min(len(extra), 4)):
        return None
    return next((q for q in (*extra, *t.fixed) if words(q) not in seen), None)


def without_ai(scope: list[str], known: dict[str, str], asked: list[Asked], extra: tuple[str, ...] = ()) -> tuple[list[dict], list[dict]]:
    """Topic states and the next question from prepared questions alone, in the shape the AI would return. `extra` fit the complaint."""
    states, question = [], []
    for key in scope:
        q = None if key in known else _fixed(BY_KEY[key], asked, extra if key == "symptoms" else ())
        got = [a for a in asked if a.topic == key and a.status in ("answered", "negative")]
        states.append({"topic": key, "quote": known.get(key) or (as_said(got[-1]) if got else ""),
                       "state": "missing" if q else "known" if got or key in known else "unavailable"})
        if q and not question:
            question.append({"topic": key, "text": q, "reason": ""})
    return states, question


def decide(scope: list[str], known: dict[str, str], asked: list[Asked], record: str, out: dict) -> tuple[dict[str, dict], dict | None]:
    """Checks what the AI returned. Gives the state of each topic and the next question, or None when there is nothing left to ask."""
    claimed = {s["topic"]: s for s in out["topics"]}
    result = {}
    for key in scope:
        t, c = BY_KEY[key], claimed.get(key, {"state": "missing", "quote": ""})
        mine = [a for a in asked if a.topic == key and a.status != "rejected"]
        state, quote = "missing", ""
        if key in known:
            state, quote = "known", known[key]
        elif c["state"] == "known" and said(c["quote"], record):
            state, quote = "known", c["quote"].strip()[:300]
        elif c["state"] == "not_needed" and not t.always:
            state = "not_needed"
        elif c["state"] == "unavailable" and any(a.status in ("unknown", "declined") for a in mine):
            state = "unavailable"
        elif sum(a.now for a in mine) >= t.most:
            state = "unclear"  # asked enough: the doctor takes over
        result[key] = {"state": state, "quote": quote}
    seen = {words(a.text) for a in asked}
    q = next(iter(out["questions"]), None)
    if q and result.get(q["topic"], {}).get("state") == "missing" and words(q["text"]) not in seen and 5 <= len(q["text"].strip()) <= 300:
        return result, {"topic": q["topic"], "text": q["text"].strip(), "reason": q["reason"].strip(), "prepared": False}
    for key in scope:
        if result[key]["state"] == "missing":
            if text := next((f for f in BY_KEY[key].fixed if words(f) not in seen), None):
                return result, {"topic": key, "text": text, "reason": "", "prepared": True}
            result[key]["state"] = "unclear"
    return result, None
