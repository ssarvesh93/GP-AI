"""Creates a clinic with everything it needs to start. Used by the setup command, the demo and public registration."""
import json
from pathlib import Path

from sqlalchemy.orm import Session

from .audit import record
from .db import set_clinic
from .models import Clinic, KnowledgeSource, Subscription


def add_clinic(db: Session, name: str, actor: str = "Setup command", **details) -> Clinic:
    clinic = Clinic(name=name, **details)
    db.add(clinic)
    db.flush()
    set_clinic(db, clinic.id)
    db.add(Subscription(clinic_id=clinic.id))
    for k in json.loads((Path(__file__).parent / "data" / "knowledge.json").read_text(encoding="utf-8")):
        db.add(KnowledgeSource(**k))
    record(db, "clinic.create", actor=actor, entity="clinic", entity_id=clinic.id)
    return clinic
