"""The numbers behind the vital-sign alerts. A doctor can change them for the clinic and put them back at any time."""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from ..audit import record
from ..clinical import safety
from ..db import utcnow
from ..models import Encounter, SafetyLimit
from ..schemas import LimitChange
from ..security import Current, doctor, get_db
from ..services import clinic_limits, names, rows, run_safety

router = APIRouter(prefix="/safety-limits", tags=["safety"])


@router.get("")
def read(cur: Current = Depends(doctor), db: Session = Depends(get_db)):
    past = rows(db, SafetyLimit, order=SafetyLimit.created_at.desc())
    now = {x.key: x for x in past if x.replaced_at is None}
    who = names(db, [i for x in past for i in (x.set_by, x.replaced_by)])
    return {
        "status": safety.RULE_STATUS,
        "limits": [{"key": k, "vital": x.vital, "label": x.label, "unit": x.unit, "default": x.default, "min": x.low, "max": x.high,
                    "above": x.above, "severity": x.severity, "step": x.step, "value": now[k].value if k in now else x.default,
                    "changed": {"by": who.get(now[k].set_by, ""), "at": now[k].created_at, "reason": now[k].reason} if k in now else None}
                   for k, x in safety.LIMITS.items()],
        "history": [{"id": x.id, "label": safety.LIMITS[x.key].label, "unit": safety.LIMITS[x.key].unit, "value": x.value, "reason": x.reason,
                     "by": who.get(x.set_by, ""), "at": x.created_at, "ended_by": who.get(x.replaced_by, ""), "ended_at": x.replaced_at}
                    for x in past if x.key in safety.LIMITS][:50],
    }


@router.put("")
def change(body: LimitChange, cur: Current = Depends(doctor), db: Session = Depends(get_db)):
    if unknown := set(body.values) - set(safety.LIMITS):
        raise HTTPException(422, f"Unknown limit: {sorted(unknown)[0]}.")
    before = clinic_limits(db)
    after = before | {k: safety.DEFAULTS[k] if v is None else round(v, 1) for k, v in body.values.items()}
    if found := safety.problems(after):
        raise HTTPException(422, " ".join(found))
    changed = [k for k in after if after[k] != before[k]]
    if changed:
        now = utcnow()
        for old in rows(db, SafetyLimit, SafetyLimit.replaced_at.is_(None), SafetyLimit.key.in_(changed)):
            old.replaced_at, old.replaced_by = now, cur.user.id
        for k in changed:
            if after[k] != safety.DEFAULTS[k]:
                db.add(SafetyLimit(key=k, value=after[k], reason=body.reason, set_by=cur.user.id))
            record(db, "safety.limit_change", user=cur.user, entity="safety_limit", entity_id=k,
                   detail={"from": before[k], "to": after[k], "default": after[k] == safety.DEFAULTS[k], "reason": body.reason})
        db.flush()
        # Consultations that are still open are checked against the new limits now, not at their next save.
        for enc in rows(db, Encounter, Encounter.status == "draft"):
            run_safety(db, enc, cur)
        db.commit()
    return read(cur, db)
