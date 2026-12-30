from datetime import timedelta
import secrets

import pyotp
import segno
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from ..audit import record
from ..clinics import add_clinic
from ..config import FEATURES, feature_on, get_settings
from ..crypto import sha256
from ..db import utcnow
from ..messaging import send_account_link
from ..models import AccountToken, Clinic, LoginSession, Membership, User
from ..schemas import ChangePassword, ForgotPassword, Login, MfaCode, RegisterDoctor, SetPassword
from ..speech import unavailable
from ..security import COOKIE, Current, check_password, get_db, hash_password, issue_link, signed_in, validate_password

router = APIRouter(prefix="/auth", tags=["auth"])
MAX_FAILURES, LOCK_MINUTES = 5, 15


def check_code(user: User, code: str) -> bool:
    """Accept the current code or its neighbours, each at most once."""
    code = code.replace(" ", "")
    if not user.mfa_secret:
        return False
    totp, step_now = pyotp.TOTP(user.mfa_secret), int(utcnow().timestamp()) // 30
    for step in (step_now - 1, step_now, step_now + 1):
        if step > user.mfa_last_step and secrets.compare_digest(totp.at(step * 30), code):
            user.mfa_last_step = step
            return True
    return False


def me_payload(cur: Current) -> dict:
    cfg = get_settings()
    return {
        "user": {"id": cur.user.id, "name": cur.user.name, "email": cur.user.email, "mfa_enabled": cur.user.mfa_enabled},
        "roles": sorted(cur.roles),
        "registration": {"number": cur.membership.registration_no, "verified": cur.membership.registration_verified,
                         "council": cur.membership.council, "qualification": cur.membership.qualification, "specialty": cur.membership.specialty},
        "clinic": {"id": cur.clinic.id, "name": cur.clinic.name, "timezone": cur.clinic.timezone,
                   "city": cur.clinic.city, "district": cur.clinic.district, "state": cur.clinic.state, "country": cur.clinic.country,
                   "address": cur.clinic.address, "phone": cur.clinic.phone,
                   "privacy_notice_version": cur.clinic.privacy_notice_version},
        "subscription_status": cur.subscription_status,
        "mfa_setup_required": cfg.mfa_required and not cur.user.mfa_enabled,
        "environment": cfg.environment, "ai_provider": cfg.ai_provider, "messaging_mode": cfg.messaging_mode,
        "features": {f: feature_on(f) for f in FEATURES},
        "speech_off": unavailable(),
        "pictures_to_ai": cfg.ai_read_images,
        "idle_minutes": cfg.session_idle_minutes,
    }


def _open_session(db: Session, request: Request, response: Response, user: User, clinic_id: str) -> None:
    cfg, token = get_settings(), secrets.token_urlsafe(32)
    db.add(LoginSession(token_hash=sha256(token), user_id=user.id, clinic_id=clinic_id,
                        expires_at=utcnow() + timedelta(hours=cfg.session_max_hours),
                        device=request.headers.get("user-agent", "")[:200]))
    response.set_cookie(COOKIE, token, max_age=cfg.session_max_hours * 3600, httponly=True, samesite="strict",
                        secure=cfg.is_production or request.headers.get("origin", "").startswith("https://"), path="/")


@router.get("/registration")
def registration():
    return {"open": get_settings().registration_open}


@router.post("/register", status_code=201)
def register(body: RegisterDoctor, request: Request, response: Response, db: Session = Depends(get_db)):
    """A doctor opens an account with a new, empty clinic. Joining an existing clinic needs an invitation from it."""
    if not get_settings().registration_open:
        raise HTTPException(403, "New registrations are closed. Ask your clinic administrator for an invitation.")
    if db.scalar(select(User.id).where(User.email == body.email)):
        raise HTTPException(409, "An account with this email already exists. Sign in, or reset your password.")
    user = User(email=body.email, name=body.name)
    validate_password(body.password, user)
    user.password_hash = hash_password(body.password)
    clinic = add_clinic(db, body.clinic_name, actor="Doctor registration", address=body.clinic_address, phone=body.phone,
                        city=body.clinic_city, district=body.clinic_district, state=body.clinic_state, country=body.clinic_country)
    db.add(user)
    db.flush()
    db.add(Membership(user_id=user.id, clinic_id=clinic.id, roles=["admin", "doctor"], registration_no=body.registration_no,
                      council=body.council, qualification=body.qualification, specialty=body.specialty))
    _open_session(db, request, response, user, clinic.id)
    record(db, "auth.register", user=user, clinic_id=clinic.id, entity="user", entity_id=user.id)
    db.commit()
    return {"step": "done"}


@router.post("/login")
def login(body: Login, request: Request, response: Response, db: Session = Depends(get_db)):
    now = utcnow()
    user = db.scalar(select(User).where(User.email == body.email))
    memberships = list(db.scalars(select(Membership).where(
        Membership.user_id == user.id, Membership.active.is_(True)).order_by(Membership.created_at))) if user else []
    home = memberships[0].clinic_id if memberships else None

    if user and user.locked_until and user.locked_until > now:
        record(db, "auth.login", clinic_id=home, user=user, outcome="locked")
        db.commit()
        raise HTTPException(429, f"Too many attempts. Try again in {LOCK_MINUTES} minutes or reset your password.")

    def fail(reason: str, message: str):
        if user:
            user.failed_logins += 1
            if user.failed_logins >= MAX_FAILURES:
                user.locked_until, user.failed_logins = now + timedelta(minutes=LOCK_MINUTES), 0
        record(db, "auth.login", clinic_id=home, user=user, actor="unknown account", outcome="denied",
               detail={"reason": reason})
        db.commit()
        raise HTTPException(401, message)

    if not check_password(body.password, user.password_hash if user else None) or not memberships:
        fail("credentials", "Email or password is incorrect.")
    if user.mfa_enabled:
        if not body.code:
            return {"step": "mfa"}
        if not check_code(user, body.code):
            fail("mfa", "That code is not valid. Wait for a new one and try again.")

    if body.clinic_id:
        member = next((m for m in memberships if m.clinic_id == body.clinic_id), None)
        if not member:
            fail("clinic", "You do not have access to that clinic.")
    elif len(memberships) > 1:
        db.commit()  # keeps the used MFA step; the next request must bring a fresh code
        clinics = db.scalars(select(Clinic).where(Clinic.id.in_([m.clinic_id for m in memberships]))).all()
        if user.mfa_enabled:
            user.mfa_last_step -= 1  # the same code may finish this sign-in once a clinic is chosen
            db.commit()
        return {"step": "clinic", "clinics": [{"id": c.id, "name": c.name} for c in clinics]}
    else:
        member = memberships[0]

    user.failed_logins, user.locked_until = 0, None
    _open_session(db, request, response, user, member.clinic_id)
    record(db, "auth.login", clinic_id=member.clinic_id, user=user, detail={"mfa": user.mfa_enabled})
    db.commit()
    return {"step": "done"}


@router.get("/me")
def me(cur: Current = Depends(signed_in)):
    return me_payload(cur)


@router.post("/logout")
def logout(response: Response, cur: Current = Depends(signed_in), db: Session = Depends(get_db)):
    cur.session.revoked_at = utcnow()
    record(db, "auth.logout", user=cur.user)
    db.commit()
    response.delete_cookie(COOKIE, path="/")
    return {"ok": True}


@router.post("/forgot-password")
def forgot_password(body: ForgotPassword, db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(User.email == body.email))
    if user:
        link = issue_link(db, user, "reset", hours=1)
        clinic_id = db.scalar(select(Membership.clinic_id).where(Membership.user_id == user.id))
        record(db, "auth.reset_requested", clinic_id=clinic_id, user=user)
        db.commit()
        send_account_link(user.email, "Reset your GP-AI password", link)
    return {"message": "If that account exists, a reset link has been sent."}


@router.post("/set-password")
def set_password(body: SetPassword, db: Session = Depends(get_db)):
    token = db.scalar(select(AccountToken).where(AccountToken.token_hash == sha256(body.token)))
    if not token or token.used_at or token.expires_at <= utcnow():
        raise HTTPException(400, "This link has expired or was already used. Request a new one.")
    user = db.get(User, token.user_id)
    validate_password(body.password, user)
    user.password_hash, token.used_at = hash_password(body.password), utcnow()
    user.failed_logins, user.locked_until = 0, None
    db.execute(update(LoginSession).where(LoginSession.user_id == user.id, LoginSession.revoked_at.is_(None))
               .values(revoked_at=utcnow()))
    clinic_id = db.scalar(select(Membership.clinic_id).where(Membership.user_id == user.id))
    record(db, "auth.password_set", clinic_id=clinic_id, user=user, detail={"purpose": token.purpose})
    db.commit()
    return {"ok": True}


@router.post("/change-password")
def change_password(body: ChangePassword, cur: Current = Depends(signed_in), db: Session = Depends(get_db)):
    if not check_password(body.current_password, cur.user.password_hash):
        raise HTTPException(400, "Your current password is incorrect.")
    validate_password(body.new_password, cur.user)
    cur.user.password_hash = hash_password(body.new_password)
    db.execute(update(LoginSession).where(LoginSession.user_id == cur.user.id, LoginSession.id != cur.session.id,
                                          LoginSession.revoked_at.is_(None)).values(revoked_at=utcnow()))
    record(db, "auth.password_changed", user=cur.user)
    db.commit()
    return {"ok": True}


@router.post("/mfa/setup")
def mfa_setup(cur: Current = Depends(signed_in), db: Session = Depends(get_db)):
    if cur.user.mfa_enabled:
        raise HTTPException(409, "Two-step sign-in is already on.")
    cur.user.mfa_secret, cur.user.mfa_last_step = pyotp.random_base32(), 0
    db.commit()
    uri = pyotp.TOTP(cur.user.mfa_secret).provisioning_uri(cur.user.email, issuer_name="GP-AI")
    return {"secret": cur.user.mfa_secret, "qr": segno.make(uri).svg_data_uri(scale=5, border=2)}


@router.post("/mfa/enable")
def mfa_enable(body: MfaCode, cur: Current = Depends(signed_in), db: Session = Depends(get_db)):
    if not check_code(cur.user, body.code):
        raise HTTPException(400, "That code is not valid. Check the time on your phone and try again.")
    cur.user.mfa_enabled = True
    record(db, "auth.mfa_enabled", user=cur.user)
    db.commit()
    return {"ok": True}


@router.post("/mfa/disable")
def mfa_disable(body: MfaCode, cur: Current = Depends(signed_in), db: Session = Depends(get_db)):
    if get_settings().mfa_required:
        raise HTTPException(403, "Two-step sign-in is required and cannot be turned off.")
    if not check_password(body.password, cur.user.password_hash) or not check_code(cur.user, body.code):
        raise HTTPException(400, "Password or code is incorrect.")
    cur.user.mfa_enabled, cur.user.mfa_secret = False, None
    record(db, "auth.mfa_disabled", user=cur.user)
    db.commit()
    return {"ok": True}


@router.get("/sessions")
def sessions(cur: Current = Depends(signed_in), db: Session = Depends(get_db)):
    rows = db.scalars(select(LoginSession).where(LoginSession.user_id == cur.user.id, LoginSession.revoked_at.is_(None),
                                                 LoginSession.expires_at > utcnow()).order_by(LoginSession.last_seen.desc()))
    return [{"id": s.id, "device": s.device, "created_at": s.created_at, "last_seen": s.last_seen,
             "current": s.id == cur.session.id} for s in rows]


@router.delete("/sessions/{session_id}")
def revoke_session(session_id: str, cur: Current = Depends(signed_in), db: Session = Depends(get_db)):
    row = db.scalar(select(LoginSession).where(LoginSession.id == session_id, LoginSession.user_id == cur.user.id))
    if not row:
        raise HTTPException(404, "Session not found.")
    row.revoked_at = utcnow()
    record(db, "auth.session_revoked", user=cur.user, entity="session", entity_id=row.id)
    db.commit()
    return {"ok": True}
