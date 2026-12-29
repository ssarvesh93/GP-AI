"""Fixed checks that the medicines, the diagnosis, the findings and the reports fit together.

They run on every change, without AI. Like the safety rules they are DEMONSTRATIVE: the clinical lead must approve each one.
They only point at a possible mismatch. The doctor decides, and nothing is changed or blocked.
"""
from dataclasses import dataclass, field

from .drugs import get_source
from .textmatch import affirmed

STATUS = "Demonstration, not clinically validated"
VIRAL = r"viral\b(?! hepatitis)|common cold|influenza|\bflu\b|dengue|chikungunya|measles|chicken ?pox"
BACTERIAL = r"bacteri\w*|pneumonia|sinusitis|otitis|uti\b|urinary (?:tract )?infection|typhoid|enteric|cellulitis|abscess|sepsis|tonsillitis|strep\w*|tubercul\w*|\btb\b|leptospir\w*|scrub"
KIDNEY = r"(?:chronic |acute )?(?:kidney|renal) (?:disease|failure|injury|impairment)|\bckd\b|\baki\b|nephropathy"
ULCER = r"(?:peptic|gastric|duodenal) ulcer|(?:gi|gastrointestinal) bleed\w*|mel(?:a)?ena|black (?:tarry )?stools?|ha?ematemesis|vomit\w* blood"
ASTHMA = r"asthma\w*|\bcopd\b|bronchospasm"
BLEEDING = r"bleed\w*|ha?emoptysis|petechiae|purpura"


@dataclass
class Case:
    age: float | None
    sex: str
    diagnosis: str
    findings: str  # complaint, history, examination and answers
    conditions: list[str]
    vitals: dict[str, float]
    limits: dict[str, float]
    labs: dict[str, tuple[str, str]]  # latest reviewed result by test: (range flag, text)
    medicines: list[tuple[str, bool]] = field(default_factory=list)  # name, prescribed now


def _item(kind, severity, title, detail, based_on, consider):
    return {"kind": kind, "severity": severity, "title": title, "detail": detail, "based_on": [b for b in based_on if b], "consider": consider}


def check(c: Case) -> list[dict]:
    src, out = get_source(), []
    known = "\n".join([c.diagnosis, *c.conditions])
    everything = "\n".join([known, c.findings])
    meds = [(name, new, src.find(name)) for name, new in c.medicines]

    def taking(*classes: str) -> list[str]:
        """Medicines in this plan or already taken that belong to one of these groups, new ones first."""
        return [n if new else f"{n} (current medicine)" for n, new, d in sorted(meds, key=lambda m: not m[1])
                if d and (set(classes) & {d["name"], *d["classes"], *d["ingredients"]})]

    def lab(test: str, flag: str) -> str:
        return c.labs[test][1] if test in c.labs and c.labs[test][0] == flag else ""

    def warn(found: list[str], fact: str | None, *args, kind="medicine_and_patient", severity="important"):
        if found and fact:
            title, detail, consider = args
            out.append(_item(kind, severity, title.format(m=found[0]), detail, [*found, fact], consider))

    viral, bacterial = affirmed(c.diagnosis, VIRAL), affirmed(everything, BACTERIAL)
    if viral and not bacterial:
        warn([m for m in taking("antibiotic") if "current medicine" not in m], f"Diagnosis: {viral}",
             "{m}: antibiotic with a viral diagnosis", "Antibiotics do not treat a viral illness, and no bacterial infection is recorded.",
             "Record the bacterial infection you are treating, or review the need for it.", kind="medicine_and_diagnosis")
    if dengue := affirmed(known, r"dengue"):
        warn(taking("nsaid", "antiplatelet", "anticoagulant"), f"Diagnosis: {dengue}", "{m}: bleeding risk in dengue",
             "This group of medicines can add to bleeding in dengue.", "Consider paracetamol for fever and check the platelet count.",
             kind="medicine_and_diagnosis")
    kidney = affirmed(known, KIDNEY) or lab("creatinine", "high")
    warn(taking("nsaid"), kidney, "{m}: kidney function", "Painkillers of this group can worsen kidney function.", "Check kidney function and consider another painkiller.")
    warn(taking("metformin"), kidney, "{m}: kidney function", "Metformin can build up when the kidneys work less well.", "Check the eGFR before you continue it.")
    warn(taking("nsaid", "corticosteroid"), affirmed(everything, ULCER), "{m}: ulcer or stomach bleeding", "This medicine raises the risk of stomach bleeding.",
         "Consider another medicine or stomach protection.")
    warn(taking("beta blocker"), affirmed(known, ASTHMA), "{m}: asthma or COPD", "Beta blockers can narrow the airways.", "Consider another group of medicine.")
    if c.sex != "male" and (pregnant := affirmed(everything, r"pregnan(?:t|cy)")):
        warn(taking("ace inhibitor", "arb", "statin", "warfarin", "methotrexate", "tetracycline", "fluoroquinolone", "nsaid"), pregnant,
             "{m}: pregnancy", "This medicine can harm the baby at some stages of pregnancy.", "Check the pregnancy advice for this medicine before you prescribe it.")
    warn(taking("ace inhibitor", "arb", "potassium-sparing diuretic"), lab("potassium", "high"), "{m}: high potassium",
         "This medicine can raise potassium further.", "Repeat the potassium and review the medicine.", kind="medicine_and_report")
    warn(taking("anticoagulant", "antiplatelet", "nsaid"), lab("platelets", "low"), "{m}: low platelets",
         "This medicine adds to the bleeding risk when platelets are low.", "Review the need for it and look for bleeding.", kind="medicine_and_report")
    warn(taking("anticoagulant"), affirmed(everything, BLEEDING), "{m}: bleeding is recorded", "This medicine makes bleeding worse.", "Assess the bleeding and check the INR where it applies.")
    if c.age is not None and c.age < 16:
        warn(taking("aspirin"), f"Age {int(c.age)}", "{m}: age under 16", "Aspirin in children is linked to Reye's syndrome.", "Consider another medicine unless a specialist has advised it.")
    top, pulse, sugar = c.vitals.get("systolic"), c.vitals.get("pulse"), c.vitals.get("glucose")
    if top is not None and top <= c.limits["systolic_low"]:
        warn(taking("ace inhibitor", "arb", "calcium channel blocker", "beta blocker", "thiazide", "nitrate"), f"Systolic BP {top:g} mmHg",
             "{m}: blood pressure is low", "This medicine lowers blood pressure further.", "Review the dose or hold it, and look for the cause.")
    if pulse is not None and pulse <= 50:
        warn(taking("beta blocker", "digoxin"), f"Pulse {pulse:g}/min", "{m}: slow pulse", "This medicine slows the heart further.", "Consider an ECG and review the medicine.")
    if sugar is not None and sugar <= 70:
        warn(taking("sulfonylurea"), f"Blood sugar {sugar:g} mg/dL", "{m}: low blood sugar", "This medicine can cause low blood sugar.", "Treat the low sugar first, then review the medicine.")

    for name, test, label in ((r"ana?emi[ac]\w*", "haemoglobin", "haemoglobin"), (r"hypothyroid\w*", "tsh", "TSH"), (r"thrombocytop\w*", "platelets", "platelet count")):
        # A long-term condition can have a normal result because it is treated, so only a new diagnosis is compared.
        if (d := affirmed(c.diagnosis, name)) and not affirmed("\n".join(c.conditions), name) and (value := lab(test, "within")):
            out.append(_item("diagnosis_and_report", "caution", f"{d.capitalize()}: the {label} is within the report's range",
                             "The latest reviewed result does not show what this diagnosis usually shows.", [f"Diagnosis: {d}", value],
                             "Check the date of the report and the reason for the diagnosis."))
    unique, seen = [], set()
    for x in out:
        if x["title"] not in seen:
            seen.add(x["title"])
            unique.append(x)
    return sorted(unique, key=lambda x: x["severity"] != "important")
