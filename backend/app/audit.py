"""Audit trail. Call `record` and then `db.commit()`; the event commits with the change it describes."""
import json

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from .crypto import sha256
from .db import utcnow
from .models import AuditEvent, AuditHead

SYSTEM_CHAIN = "system"


def _digest(e: AuditEvent) -> str:
    return sha256(json.dumps([e.prev_hash, e.chain, e.seq, e.at.isoformat(), e.actor_id, e.actor, e.action, e.entity,
                              e.entity_id, e.outcome, e.detail], sort_keys=True, default=str))


def record(db: Session, action: str, *, clinic_id: str | None = None, user=None, entity: str = "", entity_id: str = "",
           outcome: str = "ok", detail: dict | None = None, actor: str = "") -> None:
    """Add one event. `detail` holds field names, versions and codes, never clinical narrative."""
    chain = clinic_id or db.info.get("clinic_id") or SYSTEM_CHAIN
    db.flush()
    # The update takes the write lock, so sequence numbers and hashes cannot interleave.
    if not db.execute(update(AuditHead).where(AuditHead.chain == chain).values(seq=AuditHead.seq + 1)
                      .execution_options(synchronize_session=False)).rowcount:
        db.add(AuditHead(chain=chain, seq=1, hash=""))
        db.flush()
    seq, prev = db.execute(select(AuditHead.seq, AuditHead.hash).where(AuditHead.chain == chain)).one()
    event = AuditEvent(chain=chain, seq=seq, at=utcnow(), actor_id=user.id if user else None,
                       actor=user.name if user else actor, action=action, entity=entity, entity_id=entity_id or "",
                       outcome=outcome, detail=detail or {}, prev_hash=prev)
    event.hash = _digest(event)
    db.add(event)
    db.execute(update(AuditHead).where(AuditHead.chain == chain).values(hash=event.hash)
               .execution_options(synchronize_session=False))
    db.flush()


def verify(db: Session, chain: str) -> dict:
    prev, expected = "", 1
    for e in db.scalars(select(AuditEvent).where(AuditEvent.chain == chain).order_by(AuditEvent.seq)):
        if e.seq != expected or e.prev_hash != prev or e.hash != _digest(e):
            return {"intact": False, "events": expected - 1, "first_problem": expected}
        prev, expected = e.hash, expected + 1
    head = db.execute(select(AuditHead.seq, AuditHead.hash).where(AuditHead.chain == chain)).first()
    intact = (head is None and expected == 1) or (head is not None and tuple(head) == (expected - 1, prev))
    return {"intact": intact, "events": expected - 1, "first_problem": None if intact else expected}
