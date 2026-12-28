"""Deterministic safety rules engine.

Runs on every save, with no dependency on any AI provider or network. All rules here are
DEMONSTRATIVE. The clinical lead must approve each threshold, owner and review date before
real-patient use (SRS sections 10.2 and 17.3, TBD-15).
"""
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date

from .textmatch import affirmed

RULE_STATUS = "Demonstration, not clinically validated"
NEWS2 = "Illustrative bands from NEWS2 (Royal College of Physicians, 2017), for ages 16 and over"
DEMO = "GP-AI demonstration rule; clinical source to be assigned"
ADULT_AGE = 16


@dataclass
class Facts:
    age: float | None = None
    sex: str = "unknown"
    vitals: dict[str, float] = field(default_factory=dict)
    text: str = ""


@dataclass(frozen=True)
class Rule:
    id: str
    severity: str  # critical | important | info
    title: str
    condition: str  # plain-language description, shown in Administration
    action: str
    check: Callable[[Facts], str | None]  # returns the triggering finding, or None
    source: str = DEMO
    adult_only: bool = False
    version: str = "0.1"
    effective_from: date = date(2026, 12, 1)
    effective_to: date | None = None
    owner: str = "To be assigned (clinical lead)"


def _vital(key: str, label: str, unit: str, test: Callable[[float], bool]):
    def check(f: Facts):
        v = f.vitals.get(key)
        return f"{label} {v:g} {unit}" if v is not None and test(v) else None
    return check


def _terms(*groups: str):
    """Every group must be affirmed somewhere in the record."""
    def check(f: Facts):
        found = [affirmed(f.text, g) for g in groups]
        return "Recorded: " + ", ".join(found) if all(found) else None
    return check


def _bp_conflict(f: Facts):
    s, d = f.vitals.get("systolic"), f.vitals.get("diastolic")
    return f"Systolic {s:g} mmHg, diastolic {d:g} mmHg" if s is not None and d is not None and d >= s else None


def _severe_bp(f: Facts):
    s, d = f.vitals.get("systolic"), f.vitals.get("diastolic")
    if (s is not None and s >= 180) or (d is not None and d >= 120):
        return f"Blood pressure {s:g}/{d:g} mmHg" if s is not None and d is not None else "Blood pressure very high"
    return None


def _age_scope(f: Facts):
    if not f.vitals:
        return None
    if f.age is None:
        return "Age not recorded, adult limits were used"
    return f"Age {int(f.age)}, adult limits were not applied" if f.age < ADULT_AGE else None


BREATHLESS = r"breathless\w*|short(?:ness)? of breath|dyspn(?:o)?ea|difficulty (?:in )?breathing"
URGENT = "Reassess the patient now and consider emergency referral."

RULES: list[Rule] = [
    Rule("V-SPO2-CRIT", "critical", "Low oxygen saturation", "SpO₂ 91% or below",
         "Repeat the reading, assess breathing and consider urgent escalation.",
         _vital("spo2", "SpO₂", "%", lambda v: v <= 91), NEWS2, True),
    Rule("V-SPO2-IMP", "important", "Borderline oxygen saturation", "SpO₂ 92% to 93%",
         "Repeat the reading and assess breathing.", _vital("spo2", "SpO₂", "%", lambda v: 91 < v <= 93), NEWS2, True),
    Rule("V-RR-CRIT", "critical", "Respiratory rate at an extreme", "Respiratory rate 25/min or more, or 8/min or less",
         URGENT, _vital("resp_rate", "Respiratory rate", "/min", lambda v: v >= 25 or v <= 8), NEWS2, True),
    Rule("V-RR-IMP", "important", "Raised respiratory rate", "Respiratory rate 21 to 24/min",
         "Assess breathing and look for a cause.",
         _vital("resp_rate", "Respiratory rate", "/min", lambda v: 20 < v < 25), NEWS2, True),
    Rule("V-SBP-CRIT", "critical", "Low systolic blood pressure", "Systolic BP 90 mmHg or below",
         "Repeat the reading, assess perfusion and consider urgent escalation.",
         _vital("systolic", "Systolic BP", "mmHg", lambda v: v <= 90), NEWS2, True),
    Rule("V-BP-HIGH", "important", "Very high blood pressure", "Systolic BP 180 mmHg or more, or diastolic 120 mmHg or more",
         "Repeat after rest and check for symptoms of organ damage.", _severe_bp, DEMO, True),
    Rule("V-HR-CRIT", "critical", "Pulse at an extreme", "Pulse 131/min or more, or 40/min or less",
         "Recheck the pulse, consider an ECG and assess for instability.",
         _vital("pulse", "Pulse", "/min", lambda v: v >= 131 or v <= 40), NEWS2, True),
    Rule("V-HR-IMP", "important", "Fast pulse", "Pulse 111 to 130/min", "Recheck at rest and look for a cause.",
         _vital("pulse", "Pulse", "/min", lambda v: 110 < v < 131), NEWS2, True),
    Rule("V-TEMP-LOW", "critical", "Low body temperature", "Temperature 35.0 °C or below",
         "Repeat the reading and assess for sepsis or exposure.",
         _vital("temperature", "Temperature", "°C", lambda v: v <= 35), NEWS2, True),
    Rule("V-TEMP-HIGH", "important", "High fever", "Temperature 39.1 °C or above", "Assess for sepsis and hydration.",
         _vital("temperature", "Temperature", "°C", lambda v: v >= 39.1), NEWS2, True),
    Rule("D-BP-CONFLICT", "important", "Blood pressure values conflict", "Diastolic BP equal to or above systolic BP",
         "Check the entry and repeat the measurement.", _bp_conflict),
    Rule("D-AGE-SCOPE", "info", "Adult vital-sign limits need attention",
         "Vital signs entered and age is under 16 or not recorded",
         "Assess vital signs using age-appropriate limits. No children's limits are configured.", _age_scope),
    Rule("S-CHEST", "critical", "Chest pain with a high-risk feature",
         "Chest pain with sweating, radiation, breathlessness or collapse", "Assess for an acute cardiac cause now, including an ECG.",
         _terms(r"chest (?:pain|tightness|pressure|heaviness)",
                rf"sweat\w*|radiat\w*|left arm|jaw pain|syncope|collaps\w*|{BREATHLESS}")),
    Rule("S-STROKE", "critical", "Possible stroke symptoms", "Facial droop, slurred speech or one-sided weakness",
         "Record onset time and arrange emergency referral.",
         _terms(r"fac(?:e|ial) (?:droop\w*|weakness|deviation)|slurr\w+ (?:of )?speech|hemipar\w+|hemipleg\w+"
                r"|(?:one[- ]sided|left[- ]sided|right[- ]sided|sudden) weakness")),
    Rule("S-CONSCIOUS", "critical", "Altered consciousness or seizure", "Confusion, drowsiness, unresponsiveness or seizure",
         "Check airway, breathing, circulation and glucose. " + URGENT,
         _terms(r"unconscious\w*|unresponsive\w*|altered sensorium|confus(?:ed|ion)|drows\w+|seizures?|convuls\w+")),
    Rule("S-MENING", "critical", "Fever with neck stiffness", "Fever with neck stiffness or a non-blanching rash",
         "Assess for meningitis or sepsis now.",
         _terms(r"fever\w*|febrile", r"neck stiffness|stiff neck|neck rigidity|non[- ]blanching")),
    Rule("S-AIRWAY", "critical", "Possible airway or severe breathing problem",
         "Stridor, cyanosis, unable to speak in sentences, or swelling of the lips, tongue or throat", URGENT,
         _terms(r"stridor|cyanos\w+|unable to (?:speak|complete sentences)|gasping|severe breathlessness|respiratory distress"
                r"|swelling of (?:the )?(?:lips?|tongue|throat)|(?:lip|tongue|throat) swelling")),
    Rule("S-BLEED", "important", "Bleeding symptom recorded",
         "Coughing or vomiting blood, black stools or rectal bleeding", "Quantify the bleeding and check haemodynamic status.",
         _terms(r"ha?emoptysis|cough\w* (?:up )?blood|blood in (?:the )?(?:sputum|stools?|vomit)|ha?ematemesis"
                r"|vomit\w* blood|mel(?:a)?ena|black (?:tarry )?stools?|rectal bleeding")),
    Rule("S-PREG", "critical", "Pregnancy with bleeding or severe pain",
         "Pregnancy with vaginal bleeding or severe abdominal pain", "Arrange urgent obstetric assessment.",
         _terms(r"pregnan\w+", r"(?:vaginal )?bleeding|severe (?:abdominal|pelvic) pain")),
    Rule("S-SELFHARM", "critical", "Self-harm or suicidal thoughts recorded", "Suicidal thoughts, self-harm or overdose",
         "Do not leave the patient alone. Assess risk now and arrange urgent support.",
         _terms(r"suicid\w+|self[- ]harm\w*|overdose\w*|wants? to die|end (?:his|her|their|my) life")),
]


def active_rules(on: date | None = None) -> list[Rule]:
    on = on or date.today()
    return [r for r in RULES if r.effective_from <= on and (r.effective_to is None or on < r.effective_to)]


def evaluate(facts: Facts) -> list[tuple[Rule, str]]:
    """Return each triggered rule with its finding. Missing values never trigger and never reassure."""
    child = facts.age is not None and facts.age < ADULT_AGE
    hits = []
    for rule in active_rules():
        if rule.adult_only and child:
            continue
        if finding := rule.check(facts):
            hits.append((rule, finding))
    return hits
