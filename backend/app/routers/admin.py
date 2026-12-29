import csv
import io
import time
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy import func, select, text, update
from sqlalchemy.orm import Session

from ..audit import record, verify
from ..clinical import drugs, safety
from ..clinical.fhir import patient_bundle
from ..config import FEATURES, feature_on, get_settings
from ..db import engine, utcnow
from ..messaging import send_account_link
from ..models import (AIInteraction, AuditEvent, Incident, KnowledgeSource, LabResult, LoginSession, Membership, Message,
                      Patient, Subscription, Suggestion, User)
from ..schemas import (ClinicPatch, IncidentClose, IncidentIn, InviteUser, KnowledgeIn, KnowledgeStatus, MemberPatch, Reason,
                       SubscriptionPatch)
from ..security import Current, admin, current, get_db, get_or_404, issue_link, operations
from ..services import clinic_limits, dump, names, rows
from ..version import VERSION

router = APIRouter(prefix="/admin", tags=["admin"])


# --- Users -----------------------------------------------------------------------------

@router.get("/users")
def users(cur: Current = Depends(admin), db: Session = Depends(get_db)):
    found = db.execute(select(User, Membership).join(Membership, Membership.user_id == User.id)
                       .where(Membership.clinic_id == cur.clinic.id).order_by(User.name)).all()
    return [{"id": u.id, "name": u.name, "email": u.email, "roles": m.roles, "active": m.active, "mfa_enabled": u.mfa_enabled,
             "registration_no": m.registration_no, "registration_verified": m.registration_verified,
             "council": m.council, "qualification": m.qualification, "specialty": m.specialty,
             "invited": u.password_hash is None} for u, m in found]


@router.post("/users", status_code=201)
def invite(body: InviteUser, cur: Current = Depends(admin), db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(User.email == body.email))
    if user and db.scalar(select(Membership).where(Membership.user_id == user.id, Membership.clinic_id == cur.clinic.id)):
        raise HTTPException(409, "This person already has an account in this clinic.")
    new = user is None
    if new:
        user = User(email=body.email, name=body.name)
        db.add(user)
        db.flush()
    db.add(Membership(user_id=user.id, clinic_id=cur.clinic.id, roles=sorted(set(body.roles)), registration_no=body.registration_no,
                      council=body.council, qualification=body.qualification, specialty=body.specialty))
    link = issue_link(db, user, "invite", hours=72) if new else None
    record(db, "user.invite", user=cur.user, entity="user", entity_id=user.id, detail={"roles": sorted(set(body.roles))})
    db.commit()
    if link:
        send_account_link(user.email, "Set up your GP-AI account", link)
    return {"link": link}


def _member(db, cur, user_id) -> Membership:
    m = db.scalar(select(Membership).where(Membership.user_id == user_id, Membership.clinic_id == cur.clinic.id))
    if not m:
        raise HTTPException(404, "User not found.")
    return m


@router.patch("/users/{user_id}")
def change_user(user_id: str, body: MemberPatch, cur: Current = Depends(admin), db: Session = Depends(get_db)):
    m = _member(db, cur, user_id)
    new = body.model_dump(exclude_none=True)
    if user_id == cur.user.id and (new.get("active") is False or "admin" not in new.get("roles", ["admin"])):
        raise HTTPException(409, "You cannot remove your own administrator access.")
    if user_id == cur.user.id and new.get("registration_verified"):
        raise HTTPException(409, "You cannot confirm your own registration. Someone else must check it.")
    if "registration_no" in new and new["registration_no"] != m.registration_no:
        m.registration_verified = False
    for k, v in new.items():
        setattr(m, k, sorted(set(v)) if k == "roles" else v)
    if new.get("active") is False:
        db.execute(update(LoginSession).where(LoginSession.user_id == user_id, LoginSession.clinic_id == cur.clinic.id,
                                              LoginSession.revoked_at.is_(None)).values(revoked_at=utcnow()))
    record(db, "user.change", user=cur.user, entity="user", entity_id=user_id, detail=new)
    db.commit()
    return {"ok": True}


@router.post("/users/{user_id}/reset-link")
def reset_link(user_id: str, cur: Current = Depends(admin), db: Session = Depends(get_db)):
    """A set-password link the administrator hands over personally, for a user of this clinic only."""
    _member(db, cur, user_id)
    if db.scalar(select(func.count()).select_from(Membership).where(Membership.user_id == user_id)) > 1:
        raise HTTPException(403, "This person also belongs to another clinic, so they must reset their own password.")
    link = issue_link(db, db.get(User, user_id), "reset", hours=24)
    record(db, "user.reset_link", user=cur.user, entity="user", entity_id=user_id)
    db.commit()
    return {"link": link}


# --- Clinic and subscription -------------------------------------------------------------

@router.get("/clinic")
def clinic(cur: Current = Depends(admin), db: Session = Depends(get_db)):
    return {"clinic": {k: getattr(cur.clinic, k) for k in ClinicPatch.model_fields},
            "subscription": dump(db.scalar(select(Subscription).where(Subscription.clinic_id == cur.clinic.id)))}


@router.patch("/clinic")
def change_clinic(body: ClinicPatch, cur: Current = Depends(admin), db: Session = Depends(get_db)):
    new = body.model_dump(exclude_none=True)
    if "timezone" in new:
        try:
            ZoneInfo(new["timezone"])
        except (ZoneInfoNotFoundError, ValueError):
            raise HTTPException(422, "Unknown time zone. Use a name such as Asia/Kolkata.") from None
    for k, v in new.items():
        setattr(cur.clinic, k, v)
    record(db, "clinic.change", user=cur.user, entity="clinic", entity_id=cur.clinic.id, detail={"fields": sorted(new)})
    db.commit()
    return clinic(cur, db)


@router.patch("/subscription")
def change_subscription(body: SubscriptionPatch, cur: Current = Depends(admin), db: Session = Depends(get_db)):
    sub = db.scalar(select(Subscription).where(Subscription.clinic_id == cur.clinic.id))
    for k, v in body.model_dump().items():
        setattr(sub, k, v)
    record(db, "subscription.change", user=cur.user, entity="subscription", entity_id=sub.id, detail={"status": sub.status})
    db.commit()
    return clinic(cur, db)


@router.post("/export")
def export_clinic(body: Reason, cur: Current = Depends(admin), db: Session = Depends(get_db)):
    """Full clinic export for continuity. Works while a subscription is suspended, and is always audited."""
    if "doctor" not in cur.roles:
        raise HTTPException(403, "Exporting clinical records also needs the doctor role.")
    patients = rows(db, Patient)
    record(db, "clinic.export", user=cur.user, entity="clinic", entity_id=cur.clinic.id, detail={"patients": len(patients), "reason": body.reason})
    db.commit()
    return {"clinic": cur.clinic.name, "exported_at": utcnow(), "format": "HL7 FHIR R4 bundles (draft mapping)",
            "patients": [patient_bundle(db, p) for p in patients]}


# --- Audit ---------------------------------------------------------------------------------

def _audit_query(cur, action, actor):
    stmt = select(AuditEvent).where(AuditEvent.chain == cur.clinic.id)
    if action:
        stmt = stmt.where(AuditEvent.action.startswith(action, autoescape=True))
    return stmt.where(AuditEvent.actor == actor) if actor else stmt


@router.get("/audit")
def audit(action: str = Query("", max_length=60), actor: str = Query("", max_length=200), before: int | None = None,
          cur: Current = Depends(admin), db: Session = Depends(get_db)):
    stmt = _audit_query(cur, action, actor)
    if before:
        stmt = stmt.where(AuditEvent.seq < before)
    found = db.scalars(stmt.order_by(AuditEvent.seq.desc()).limit(50)).all()
    return [{k: getattr(e, k) for k in ("seq", "at", "actor", "action", "entity", "entity_id", "outcome", "detail")} for e in found]


@router.get("/audit/verify")
def audit_verify(cur: Current = Depends(admin), db: Session = Depends(get_db)):
    return verify(db, cur.clinic.id)


@router.get("/audit.csv")
def audit_csv(cur: Current = Depends(admin), db: Session = Depends(get_db)):
    record(db, "audit.export", user=cur.user)
    db.commit()
    buf = io.StringIO()
    out = csv.writer(buf)
    out.writerow(["seq", "time_utc", "actor", "action", "entity", "entity_id", "outcome", "detail", "hash"])
    safe = lambda v: f"'{v}" if str(v)[:1] in ("=", "+", "-", "@") else v  # noqa: E731  stops spreadsheet formulas
    for e in db.scalars(_audit_query(cur, "", "").order_by(AuditEvent.seq)):
        out.writerow([safe(v) for v in (e.seq, e.at.isoformat(), e.actor, e.action, e.entity, e.entity_id, e.outcome, e.detail, e.hash)])
    return Response(buf.getvalue(), media_type="text/csv", headers={"Content-Disposition": 'attachment; filename="audit.csv"'})


# --- Knowledge, rules, incidents -----------------------------------------------------------

@router.get("/knowledge")
def knowledge(cur: Current = Depends(current), db: Session = Depends(get_db)):
    return [dump(k) for k in rows(db, KnowledgeSource, order=KnowledgeSource.title)]


@router.post("/knowledge", status_code=201)
def add_knowledge(body: KnowledgeIn, cur: Current = Depends(admin), db: Session = Depends(get_db)):
    k = KnowledgeSource(**body.model_dump())
    db.add(k)
    db.flush()
    record(db, "knowledge.create", user=cur.user, entity="knowledge", entity_id=k.id, detail={"version": k.version})
    db.commit()
    return dump(k)


@router.patch("/knowledge/{source_id}")
def knowledge_status(source_id: str, body: KnowledgeStatus, cur: Current = Depends(admin), db: Session = Depends(get_db)):
    k = get_or_404(db, KnowledgeSource, source_id, "Source")
    k.status = body.status
    record(db, "knowledge.status", user=cur.user, entity="knowledge", entity_id=k.id, detail={"status": k.status})
    db.commit()
    return dump(k)


@router.post("/knowledge/{source_id}/approve")
def approve_knowledge(source_id: str, cur: Current = Depends(current), db: Session = Depends(get_db)):
    if "doctor" not in cur.roles:
        raise HTTPException(403, "A doctor must approve clinical knowledge.")
    k = get_or_404(db, KnowledgeSource, source_id, "Source")
    k.approved, k.owner = True, cur.user.name
    record(db, "knowledge.approve", user=cur.user, entity="knowledge", entity_id=k.id, detail={"version": k.version})
    db.commit()
    return dump(k)


@router.get("/rules")
def rules(cur: Current = Depends(current), db: Session = Depends(get_db)):
    limits = clinic_limits(db)
    active = {r.id for r in safety.active_rules()}
    src = drugs.get_source()
    return {"status": safety.RULE_STATUS, "drug_source": {"name": src.name, "version": src.version},
            "rules": [{k: getattr(r, k) for k in ("id", "severity", "title", "action", "source", "version", "effective_from", "owner", "adult_only")}
                      | {"active": r.id in active, "condition": safety.describe(r, limits)} for r in safety.RULES]}


@router.post("/incidents", status_code=201)
def report_incident(body: IncidentIn, cur: Current = Depends(current), db: Session = Depends(get_db)):
    i = Incident(reported_by=cur.user.id, **body.model_dump())
    db.add(i)
    db.flush()
    record(db, "incident.report", user=cur.user, entity="incident", entity_id=i.id, detail={"feature": i.feature, "severity": i.severity})
    db.commit()
    return {"id": i.id}


@router.get("/incidents")
def incidents(cur: Current = Depends(admin), db: Session = Depends(get_db)):
    found = rows(db, Incident, order=Incident.created_at.desc())
    who = names(db, [i.reported_by for i in found])
    return [dump(i) | {"reported_by_name": who.get(i.reported_by, "")} for i in found]


@router.post("/incidents/{incident_id}/close")
def close_incident(incident_id: str, body: IncidentClose, cur: Current = Depends(admin), db: Session = Depends(get_db)):
    i = get_or_404(db, Incident, incident_id, "Incident")
    i.status, i.resolution = "closed", body.resolution
    record(db, "incident.close", user=cur.user, entity="incident", entity_id=i.id)
    db.commit()
    return {"ok": True}


# --- Operations and quality -------------------------------------------------------------------

@router.get("/system")
def system(cur: Current = Depends(operations), db: Session = Depends(get_db)):
    """Counts and status only: no patient content, so the technical role can see it."""
    cfg = get_settings()
    start = time.perf_counter()
    db.execute(text("SELECT 1"))
    db_ms = round((time.perf_counter() - start) * 1000, 1)
    count = lambda model, *where: db.scalar(select(func.count()).select_from(model).where(*where)) or 0  # noqa: E731
    by = lambda col: dict(db.execute(select(col, func.count()).group_by(col)).all())  # noqa: E731
    folder: Path = cfg.storage_dir / cur.clinic.id
    backups = sorted((cfg.storage_dir.parent / "backups").glob("gpai-*.zip"))
    return {
        "version": VERSION, "features_off": [f for f in FEATURES if not feature_on(f)],
        "environment": cfg.environment, "database": engine.dialect.name, "database_ms": db_ms,
        "storage_mb": round(sum(f.stat().st_size for f in folder.glob("*")) / 1e6, 1) if folder.exists() else 0,
        "last_backup": backups[-1].name if backups else None, "mfa_required": cfg.mfa_required,
        "ai": {"provider": cfg.ai_provider, "calls": count(AIInteraction), "failed": count(AIInteraction, AIInteraction.status == "failed"),
               "average_ms": round(db.scalar(select(func.avg(AIInteraction.latency_ms))) or 0)},
        "messages": {"mode": cfg.messaging_mode, "by_status": by(Message.status)},
        "quality": {"suggestions": by(Suggestion.action), "lab_values": by(LabResult.status),
                    "lab_corrected": count(LabResult, LabResult.original.is_not(None))},
    }
