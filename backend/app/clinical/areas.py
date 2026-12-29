"""Cases without identity: which illnesses, symptoms and medicines were seen, in which week and area.

`store_case` copies one finalized consultation into case_records and case_codes, leaving out everything that names a person: no name,
contact detail, record number, doctor, exact date or free text. The full region and disease dashboard of the final version is meant to
read these two tables and nothing else. See docs/AREA-DATA.md.
"""
import json
import re
from collections import Counter
from datetime import date, timedelta
from functools import lru_cache
from pathlib import Path
from zoneinfo import ZoneInfo

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from ..crypto import lookup_hash
from ..db import set_clinic
from ..models import CaseCode, CaseRecord, Clinic, Encounter, HistoryQuestion, Medication, MedicationOrder, Patient
from ..services import patient_age, rows
from .drugs import get_source
from .textmatch import affirmed, clauses

BANDS = [(5, "0-4"), (15, "5-14"), (25, "15-24"), (45, "25-44"), (65, "45-64")]
_DOUBT = re.compile(r"\?|\b(?:suspect\w*|possibl\w*|probabl\w*|likely|rule out|r/o|to exclude|query|differential|versus|vs)\b", re.I)
NO_CODE = "not_in_list"


@lru_cache
def code_list() -> dict:
    data = json.loads((Path(__file__).parent.parent / "data" / "illness_codes.json").read_text(encoding="utf-8"))
    return {"version": data["version"], "symptom": {c: (label, "", words) for c, label, words in data["symptoms"]},
            "diagnosis": {c: (label, icd, words) for c, label, icd, words in data["diagnoses"]}}


def label(kind: str, code: str) -> str:
    if code == NO_CODE:
        return "Not in the illness list"
    known = code_list().get(kind, {})
    return known[code][0] if code in known else code.replace("_", " ").capitalize()


def age_band(age: float | None) -> str:
    return "unknown" if age is None else next((name for top, name in BANDS if age < top), "65+")


def place_name(text: str | None) -> str:
    """One spelling for "goa", "GOA " and "Goa", so that they are counted together. Digits are dropped: they can be a house number."""
    clean = re.sub(r"[^\w\s.'-]|\d", " ", text or "")
    clean = re.sub(r"\s+", " ", clean).strip(" .-'")
    return " ".join(w[0].upper() + w[1:].lower() for w in clean.split())[:80]


def _locality(p: Patient) -> str:
    """Left out when it reads like an address or contains the patient's own name."""
    name = place_name(p.locality)
    words = name.lower().split()
    return "" if len(words) > 4 or set(words) & {w for w in p.name.lower().split() if len(w) > 2} else name


def symptoms(text: str) -> list[str]:
    return [c for c, (_, _, words) in code_list()["symptom"].items() if affirmed(text, words)]


def diagnoses(text: str) -> dict[str, str]:
    """Code: "stated", or "suspected" when the doctor wrote it with doubt."""
    out: dict[str, str] = {}
    for c, (_, _, words) in code_list()["diagnosis"].items():
        found = [p for p in clauses(text) if affirmed(p, words)]
        if found:
            out[c] = "suspected" if all(_DOUBT.search(p) for p in found) else "stated"
    if "typhoid" in out or "dengue" in out or "influenza" in out:
        out.pop("viral_fever", None)
    return out or ({NO_CODE: "stated"} if text.strip() else {})


def _medicine(name: str) -> str:
    """Only names from the medicine list are kept. A typing error or a note in this field could say who the patient is."""
    known = get_source().find(name)
    return known["name"].replace(" ", "_")[:60] if known else NO_CODE


def case_key(encounter_id: str) -> str:
    return lookup_hash("case:" + encounter_id)


def remove_case(db: Session, enc: Encounter) -> None:
    old = select(CaseRecord.id).where(CaseRecord.case_key == case_key(enc.id))
    db.execute(delete(CaseCode).where(CaseCode.case_id.in_(old)).execution_options(synchronize_session=False))
    db.execute(delete(CaseRecord).where(CaseRecord.case_key == case_key(enc.id)).execution_options(synchronize_session=False))


def store_case(db: Session, enc: Encounter, clinic: Clinic) -> None:
    remove_case(db, enc)
    p = db.get(Patient, enc.patient_id)
    seen = enc.created_at.astimezone(ZoneInfo(clinic.timezone)).date()
    known = any((p.district, p.state, p.city, p.locality, p.pin_code))
    place = p if known else clinic
    pin = re.sub(r"\s", "", p.pin_code or "")
    case = CaseRecord(
        case_key=case_key(enc.id), week=seen - timedelta(days=seen.weekday()), age_band=age_band(patient_age(p, seen)), sex=p.sex,
        locality=_locality(p), pin_area=pin[:3] if re.fullmatch(r"\d{6}", pin) else "",
        city=place_name(place.city), district=place_name(place.district), state=place_name(place.state), country=place_name(place.country or clinic.country),
        place_source="patient" if known else "clinic" if place.district or place.state or place.city else "unknown", code_list=code_list()["version"])
    db.add(case)
    db.flush()
    answers = rows(db, HistoryQuestion, HistoryQuestion.encounter_id == enc.id, HistoryQuestion.answer_status == "answered")
    told = "\n".join([enc.complaint, enc.history, *(f"{a.text}\n{a.answer}" if a.answer.strip().lower().startswith("yes") else a.answer for a in answers)])
    codes = {("symptom", c): "stated" for c in symptoms(told)}
    codes |= {("diagnosis", c): sure for c, sure in diagnoses(enc.assessment).items()}
    # What was taken before the visit is kept apart from what was given at it: only the first can have caused the illness.
    codes |= {("medicine_taken", _medicine(m.drug)): "stated" for m in rows(
        db, Medication, Medication.patient_id == p.id, Medication.status.in_(["current", "unverified"]))}
    codes |= {("medicine_given", _medicine(o.drug)): "stated" for o in rows(db, MedicationOrder, MedicationOrder.encounter_id == enc.id)}
    for (kind, code), sure in codes.items():
        db.add(CaseCode(case_id=case.id, kind=kind, code=code, certainty=sure))
    db.flush()


def fill_in(db: Session) -> int:
    """Adds cases for consultations finalized before this table existed."""
    count = 0
    for clinic in db.scalars(select(Clinic)).all():
        set_clinic(db, clinic.id)
        have = set(db.scalars(select(CaseRecord.case_key)))
        for enc in rows(db, Encounter, Encounter.status == "finalized"):
            if case_key(enc.id) not in have:
                store_case(db, enc, clinic)
                count += 1
        db.commit()
    return count


# --- The small monitor on the Today page ------------------------------------------------------

WEEKS, SMALL = 5, 3  # this week and the four before it; fewer cases than SMALL are never called a rise


def monitor(db: Session, clinic: Clinic, today: date) -> dict:
    """Counts for this clinic only. A signal is a reason to look, not proof of an outbreak."""
    this = today - timedelta(days=today.weekday())
    weeks = [this - timedelta(weeks=n) for n in range(WEEKS - 1, -1, -1)]
    cases = rows(db, CaseRecord, CaseRecord.week >= weeks[0], CaseRecord.week <= this, order=CaseRecord.week)
    by_id = {c.id: c for c in cases}
    codes = rows(db, CaseCode, CaseCode.case_id.in_(by_id), CaseCode.kind.in_(["symptom", "diagnosis"]), order=CaseCode.code) if by_id else []

    def lines(kind: str) -> list[dict]:
        found: dict[str, Counter] = {}
        areas: dict[str, Counter] = {}
        for c in codes:
            if c.kind == kind and c.code != NO_CODE:
                case = by_id[c.case_id]
                found.setdefault(c.code, Counter())[case.week] += 1
                if case.week >= weeks[-2]:
                    areas.setdefault(c.code, Counter())[case.locality or case.city or case.district or case.state] += 1
        out = []
        for code, n in found.items():
            counts = [n[w] for w in weeks]
            # The current week is not over, so the last two weeks together are compared with the usual two weeks before them.
            recent, usual = counts[-1] + counts[-2], sum(counts[:-2]) / (WEEKS - 2) * 2
            where = [(a, k) for a, k in areas.get(code, Counter()).most_common(3) if a]
            out.append({"code": code, "label": label(kind, code), "weeks": counts, "recent": recent, "rising": recent >= SMALL and recent >= 2 * usual,
                        "areas": [{"name": a, "count": k} for a, k in where]})
        return sorted(out, key=lambda x: (not x["rising"], -x["recent"], -sum(x["weeks"])))[:6]

    uncoded = {c.case_id for c in codes if c.kind == "diagnosis" and c.code == NO_CODE}
    return {"weeks": weeks, "cases": len(cases), "illnesses": lines("diagnosis"), "symptoms": lines("symptom"), "not_in_list": len(uncoded),
            "without_place": sum(c.place_source != "patient" for c in cases)}
