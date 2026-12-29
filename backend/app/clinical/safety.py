"""Deterministic safety rules engine.

Runs on every save, with no dependency on any AI provider or network. All rules here are
DEMONSTRATIVE. The clinical lead must approve each threshold, owner and review date before
real-patient use (SRS sections 10.2 and 17.3, TBD-15).

The numbers a rule compares with are in LIMITS. A clinic can change them on the Alert limits page.
"""
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date

from .textmatch import affirmed

RULE_STATUS = "Demonstration, not clinically validated"
NEWS2 = "Illustrative bands from NEWS2 (Royal College of Physicians, 2017), for ages 16 and over"
DEMO = "GP-AI demonstration rule; clinical source to be assigned"
ADULT_AGE = 16


@dataclass(frozen=True)
class Limit:
    vital: str
    label: str
    unit: str
    default: float
    low: float   # a clinic can choose a value from low to high, so that no alert can be switched off by accident
    high: float
    above: bool  # True: alert at this value or more. False: at this value or less.
    severity: str
    step: float = 1


LIMITS: dict[str, Limit] = {
    "spo2_critical": Limit("spo2", "Low oxygen saturation", "%", 91, 80, 95, False, "critical"),
    "spo2_important": Limit("spo2", "Borderline oxygen saturation", "%", 93, 82, 98, False, "important"),
    "resp_high_critical": Limit("resp_rate", "Very fast breathing", "/min", 25, 20, 40, True, "critical"),
    "resp_high_important": Limit("resp_rate", "Fast breathing", "/min", 21, 16, 35, True, "important"),
    "resp_low_critical": Limit("resp_rate", "Very slow breathing", "/min", 8, 5, 12, False, "critical"),
    "systolic_low": Limit("systolic", "Low systolic blood pressure", "mmHg", 90, 70, 110, False, "critical"),
    "systolic_high": Limit("systolic", "Very high systolic blood pressure", "mmHg", 180, 140, 220, True, "important"),
    "diastolic_high": Limit("diastolic", "Very high diastolic blood pressure", "mmHg", 120, 90, 140, True, "important"),
    "pulse_high_critical": Limit("pulse", "Very fast pulse", "/min", 131, 100, 180, True, "critical"),
    "pulse_high_important": Limit("pulse", "Fast pulse", "/min", 111, 80, 170, True, "important"),
    "pulse_low_critical": Limit("pulse", "Very slow pulse", "/min", 40, 30, 60, False, "critical"),
    "temperature_high": Limit("temperature", "High fever", "°C", 39.1, 37.5, 41, True, "important", 0.1),
    "temperature_low": Limit("temperature", "Low body temperature", "°C", 35, 32, 36, False, "critical", 0.1),
    "glucose_low": Limit("glucose", "Low blood sugar", "mg/dL", 54, 40, 80, False, "critical"),
    "glucose_high": Limit("glucose", "Very high blood sugar", "mg/dL", 300, 180, 500, True, "important"),
}
DEFAULTS: dict[str, float] = {k: x.default for k, x in LIMITS.items()}
# Each pair must stay in this order, or one alert would hide the other.
ORDER = [("spo2_critical", "spo2_important"), ("resp_low_critical", "resp_high_important"), ("resp_high_important", "resp_high_critical"),
         ("systolic_low", "systolic_high"), ("pulse_low_critical", "pulse_high_important"), ("pulse_high_important", "pulse_high_critical"),
         ("temperature_low", "temperature_high"), ("glucose_low", "glucose_high")]


def problems(limits: dict[str, float]) -> list[str]:
    """Why these limits cannot be used together. An empty list means that they can."""
    out = [f"{x.label}: choose a value from {x.low:g} to {x.high:g} {x.unit}." for k, x in LIMITS.items() if not x.low <= limits[k] <= x.high]
    out += [f"“{LIMITS[a].label}” must be below “{LIMITS[b].label}”." for a, b in ORDER if limits[a] >= limits[b]]
    return out


@dataclass
class Facts:
    age: float | None = None
    sex: str = "unknown"
    vitals: dict[str, float] = field(default_factory=dict)
    text: str = ""
    limits: dict[str, float] = field(default_factory=lambda: dict(DEFAULTS))


@dataclass(frozen=True)
class Rule:
    id: str
    severity: str  # critical | important | info
    title: str
    condition: str  # plain-language description with the names of its limits, see `describe`
    action: str
    check: Callable[[Facts], str | None]  # returns the triggering finding, or None
    source: str = DEMO
    adult_only: bool = False
    version: str = "0.1"
    effective_from: date = date(2026, 12, 1)
    effective_to: date | None = None
    owner: str = "To be assigned (clinical lead)"
    uses: tuple[str, ...] = ()  # the limits this rule compares with


def describe(rule: Rule, limits: dict[str, float] | None = None) -> str:
    return rule.condition.format(**{k: f"{v:g}" for k, v in (limits or DEFAULTS).items()}) if rule.uses else rule.condition


def _vital(key: str, label: str, unit: str, *limits: str, below: str = "", under: str = ""):
    """Triggers at any of `limits`. `below` and `under` name the stricter limit that has its own, more serious rule."""
    def check(f: Facts):
        v = f.vitals.get(key)
        if v is None or not any(v >= f.limits[k] if LIMITS[k].above else v <= f.limits[k] for k in limits):
            return None
        if (below and v >= f.limits[below]) or (under and v <= f.limits[under]):
            return None
        return f"{label} {v:g} {unit}"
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
    if (s is not None and s >= f.limits["systolic_high"]) or (d is not None and d >= f.limits["diastolic_high"]):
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
    Rule("V-SPO2-CRIT", "critical", "Low oxygen saturation", "SpO₂ {spo2_critical}% or below",
         "Repeat the reading, assess breathing and consider urgent escalation.",
         _vital("spo2", "SpO₂", "%", "spo2_critical"), NEWS2, True, uses=("spo2_critical",)),
    Rule("V-SPO2-IMP", "important", "Borderline oxygen saturation", "SpO₂ above {spo2_critical}%, up to {spo2_important}%",
         "Repeat the reading and assess breathing.", _vital("spo2", "SpO₂", "%", "spo2_important", under="spo2_critical"), NEWS2, True,
         uses=("spo2_important", "spo2_critical")),
    Rule("V-RR-CRIT", "critical", "Respiratory rate at an extreme",
         "Respiratory rate {resp_high_critical}/min or more, or {resp_low_critical}/min or less", URGENT,
         _vital("resp_rate", "Respiratory rate", "/min", "resp_high_critical", "resp_low_critical"), NEWS2, True,
         uses=("resp_high_critical", "resp_low_critical")),
    Rule("V-RR-IMP", "important", "Raised respiratory rate", "Respiratory rate from {resp_high_important}/min, below {resp_high_critical}/min",
         "Assess breathing and look for a cause.",
         _vital("resp_rate", "Respiratory rate", "/min", "resp_high_important", below="resp_high_critical"), NEWS2, True,
         uses=("resp_high_important", "resp_high_critical")),
    Rule("V-SBP-CRIT", "critical", "Low systolic blood pressure", "Systolic BP {systolic_low} mmHg or below",
         "Repeat the reading, assess perfusion and consider urgent escalation.",
         _vital("systolic", "Systolic BP", "mmHg", "systolic_low"), NEWS2, True, uses=("systolic_low",)),
    Rule("V-BP-HIGH", "important", "Very high blood pressure",
         "Systolic BP {systolic_high} mmHg or more, or diastolic {diastolic_high} mmHg or more",
         "Repeat after rest and check for symptoms of organ damage.", _severe_bp, DEMO, True, uses=("systolic_high", "diastolic_high")),
    Rule("V-HR-CRIT", "critical", "Pulse at an extreme", "Pulse {pulse_high_critical}/min or more, or {pulse_low_critical}/min or less",
         "Recheck the pulse, consider an ECG and assess for instability.",
         _vital("pulse", "Pulse", "/min", "pulse_high_critical", "pulse_low_critical"), NEWS2, True,
         uses=("pulse_high_critical", "pulse_low_critical")),
    Rule("V-HR-IMP", "important", "Fast pulse", "Pulse from {pulse_high_important}/min, below {pulse_high_critical}/min",
         "Recheck at rest and look for a cause.",
         _vital("pulse", "Pulse", "/min", "pulse_high_important", below="pulse_high_critical"), NEWS2, True,
         uses=("pulse_high_important", "pulse_high_critical")),
    Rule("V-TEMP-LOW", "critical", "Low body temperature", "Temperature {temperature_low} °C or below",
         "Repeat the reading and assess for sepsis or exposure.",
         _vital("temperature", "Temperature", "°C", "temperature_low"), NEWS2, True, uses=("temperature_low",)),
    Rule("V-TEMP-HIGH", "important", "High fever", "Temperature {temperature_high} °C or above", "Assess for sepsis and hydration.",
         _vital("temperature", "Temperature", "°C", "temperature_high"), NEWS2, True, uses=("temperature_high",)),
    Rule("V-GLU-LOW", "critical", "Low blood sugar", "Blood sugar {glucose_low} mg/dL or below",
         "Treat as low blood sugar now, repeat the reading and look for the cause.",
         _vital("glucose", "Blood sugar", "mg/dL", "glucose_low"), DEMO, uses=("glucose_low",)),
    Rule("V-GLU-HIGH", "important", "Very high blood sugar", "Blood sugar {glucose_high} mg/dL or more",
         "Repeat the reading, check hydration and consider testing for ketones.",
         _vital("glucose", "Blood sugar", "mg/dL", "glucose_high"), DEMO, uses=("glucose_high",)),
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
            if changed := [k for k in rule.uses if facts.limits[k] != DEFAULTS[k]]:
                # The alert itself says that the clinic's own limit was used, so the record stays clear after a later change.
                finding += f" (limits set by this clinic: {', '.join(f'{LIMITS[k].label.lower()} {facts.limits[k]:g} {LIMITS[k].unit}' for k in changed)})"
            hits.append((rule, finding))
    return hits
