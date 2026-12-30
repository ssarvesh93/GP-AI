"""Filling the prescription from what the doctor says. The doctor saves or dismisses every line."""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..ai.gateway import run_task
from ..audit import record
from ..clinical import dictation
from ..config import feature_on
from ..crypto import sha256
from ..models import Encounter, MedicationOrder
from ..schemas import HeardMedicinesDismiss, HeardMedicinesSave
from ..security import Current, doctor, get_db
from ..services import dump, open_encounter, rows, touch, workspace
from .listening import _done, _heard

router = APIRouter(tags=["heard medicines"])
MOST_CHARS, OVERLAP = 60_000, 200


def _locked(db: Session, encounter_id: str) -> Encounter:
    """The newest state, held until the end of the request, so that an answer of the AI and a click of the doctor cannot overwrite each other."""
    db.flush()
    db.expire_all()
    db.scalar(select(Encounter).where(Encounter.id == encounter_id).with_for_update())
    return open_encounter(db, encounter_id)


@router.post("/encounters/{encounter_id}/listening/medicines")
def look(encounter_id: str, again: bool = False, cur: Current = Depends(doctor), db: Session = Depends(get_db)):
    """Looks for medicines in what was said since the last time. `again`: the doctor asked, so look even if nothing suggests one."""
    enc = open_encounter(db, encounter_id)
    text, _ = _heard(db, enc, required=again)
    state = enc.heard_medicines or {"seen": 0, "basis": "", "items": []}
    if not feature_on("spoken_medicines"):
        if again:
            raise HTTPException(409, "Filling the prescription from the conversation is switched off for now.")
        return _done(db, enc)
    if not again and (state["basis"] == sha256(text) or not dictation.worth_asking(text[max(0, state["seen"] - OVERLAP):])):
        return _done(db, enc)
    fill(db, enc.id, cur, text, kept=True)
    return _done(db, db.get(Encounter, enc.id))


def fill(db: Session, encounter_id: str, cur: Current, text: str, kept: bool = False) -> None:
    """`kept`: the text is the recorded conversation. Otherwise it was only said to Drishti."""
    enc = db.get(Encounter, encounter_id)
    result = run_task(db, enc, cur, "medicines", heard=text[-MOST_CHARS:], extra={
        "already_listed": [i["drug"] for i in (enc.heard_medicines or {}).get("items", [])]})
    if result.status != "ok":
        db.commit()
        raise HTTPException(502, result.error)
    found = dictation.checked(result.output["medicines"], text)
    enc = _locked(db, enc.id)
    if kept and not _heard(db, enc, required=False)[0].startswith(text[:2000]):  # the recording was deleted meanwhile
        return
    state = enc.heard_medicines or {"seen": 0, "basis": "", "items": []}
    items = dictation.merge(state["items"], found, [dump(o) for o in rows(db, MedicationOrder, MedicationOrder.encounter_id == enc.id)])
    enc.heard_medicines = {**state, **({"seen": len(text), "basis": sha256(text)} if kept else {}), "items": items}
    if new := {i["id"] for i in items} - {i["id"] for i in state["items"]}:
        record(db, "prescription.heard", user=cur.user, entity="encounter", entity_id=enc.id, detail={"count": len(new)})


@router.post("/encounters/{encounter_id}/heard-medicines/save")
def save(encounter_id: str, body: HeardMedicinesSave, cur: Current = Depends(doctor), db: Session = Depends(get_db)):
    """The doctor puts lines into the prescription, as heard or corrected. A medicine that is already there is changed, not added twice."""
    enc = _locked(db, encounter_id)
    items = [dict(i) for i in (enc.heard_medicines or {}).get("items", [])]
    orders = rows(db, MedicationOrder, MedicationOrder.encounter_id == enc.id)
    for line in body.items:
        item = next((i for i in items if i["id"] == line.id and i["state"] == "waiting"), None)
        if not item or item["rev"] != line.rev:
            raise HTTPException(409, "What was heard has just changed. Please check it again.")
        item["state"] = "saved"
        fields = line.order.model_dump()
        o = next((o for o in orders if dictation.same_drug(o.drug, line.order.drug)), None)
        if o:
            for k, v in fields.items():
                if v:
                    setattr(o, k, v)
        else:
            o = MedicationOrder(encounter_id=enc.id, prescribed_by=cur.user.id, **fields)
            orders.append(o)
            db.add(o)
        db.flush()
        record(db, "prescription.create_heard", user=cur.user, entity="medication_order", entity_id=o.id,
               detail={"corrected": any(fields[k] != item[k] for k in fields)})
    enc.heard_medicines = enc.heard_medicines | {"items": items}
    touch(db, enc, cur)
    return _workspace(db, enc)


@router.post("/encounters/{encounter_id}/heard-medicines/dismiss")
def dismiss(encounter_id: str, body: HeardMedicinesDismiss, cur: Current = Depends(doctor), db: Session = Depends(get_db)):
    enc = _locked(db, encounter_id)
    state = enc.heard_medicines or {"items": []}
    enc.heard_medicines = state | {"items": [i | {"state": "dismissed"} if i["id"] in body.ids and i["state"] == "waiting" else i for i in state["items"]]}
    record(db, "prescription.heard_dismissed", user=cur.user, entity="encounter", entity_id=enc.id, detail={"count": len(body.ids)})
    return _workspace(db, enc)


def _workspace(db: Session, enc: Encounter) -> dict:
    out = workspace(db, enc)
    db.commit()
    return out
