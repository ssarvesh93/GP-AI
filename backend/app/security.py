"""Passwords, login sessions and server-side permission checks."""
import re
import secrets
from dataclasses import dataclass
from datetime import timedelta

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from fastapi import Depends, HTTPException, Request
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from .config import get_settings
from .crypto import sha256
from .db import SessionLocal, set_clinic, utcnow
from .models import AccountToken, Clinic, LoginSession, Membership, Subscription, User

COOKIE = "gpai_session"
_hasher = PasswordHasher()
_DUMMY_HASH = _hasher.hash(secrets.token_hex(8))


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def check_password(password: str, stored: str | None) -> bool:
    # Always verify something, so response time does not reveal whether an account exists.
    try:
        return _hasher.verify(stored or _DUMMY_HASH, password) and stored is not None
    except (VerificationError, InvalidHashError):
        return False


def validate_password(password: str, user: User) -> None:
    if len(password) < 12:
        raise HTTPException(422, "Use at least 12 characters.")
    if len(set(password)) < 6 or re.fullmatch(r"(password|qwerty|12345|gpai|gp-ai).*", password.lower()):
        raise HTTPException(422, "That password is too easy to guess. Try a few unrelated words.")
    if user.email.split("@")[0].lower() in password.lower():
        raise HTTPException(422, "Do not include your email name in the password.")


def issue_link(db: Session, user: User, purpose: str, hours: int) -> str:
    """Create a single-use link; earlier unused links for this account stop working."""
    db.execute(update(AccountToken).where(AccountToken.user_id == user.id, AccountToken.used_at.is_(None))
               .values(used_at=utcnow()))
    token = secrets.token_urlsafe(32)
    db.add(AccountToken(token_hash=sha256(token), user_id=user.id, purpose=purpose,
                        expires_at=utcnow() + timedelta(hours=hours)))
    # The token sits after '#', so browsers never send it to a server or write it to access logs.
    return f"{get_settings().app_url}/set-password#{token}"


@dataclass
class Current:
    user: User
    membership: Membership
    clinic: Clinic
    session: LoginSession
    subscription_status: str

    @property
    def roles(self) -> set[str]:
        return set(self.membership.roles)


def get_db():
    with SessionLocal() as db:
        yield db


def _load_session(request: Request, db: Session) -> Current:
    token = request.cookies.get(COOKIE)
    if not token:
        raise HTTPException(401, "Please sign in.")
    cfg, now = get_settings(), utcnow()
    row = db.scalar(select(LoginSession).where(LoginSession.token_hash == sha256(token)))
    if not row or row.revoked_at or row.expires_at <= now \
            or row.last_seen <= now - timedelta(minutes=cfg.session_idle_minutes):
        raise HTTPException(401, "Your session has ended. Please sign in again.")
    member = db.scalar(select(Membership).where(Membership.user_id == row.user_id,
                                                Membership.clinic_id == row.clinic_id, Membership.active.is_(True)))
    if not member:
        raise HTTPException(401, "Your access to this clinic has been removed.")
    if now - row.last_seen > timedelta(seconds=60):
        db.execute(update(LoginSession).where(LoginSession.id == row.id).values(last_seen=now))
        db.commit()
    sub = db.scalar(select(Subscription.status).where(Subscription.clinic_id == row.clinic_id)) or "active"
    set_clinic(db, row.clinic_id)
    return Current(db.get(User, row.user_id), member, db.get(Clinic, row.clinic_id), row, sub)


def signed_in(request: Request, db: Session = Depends(get_db)) -> Current:
    """Any signed-in user, including one who still has to set up MFA."""
    return _load_session(request, db)


def current(cur: Current = Depends(signed_in)) -> Current:
    if get_settings().mfa_required and not cur.user.mfa_enabled:
        raise HTTPException(403, "Set up two-step sign-in in Account settings to continue.")
    return cur


def _require(*roles: str):
    def dep(cur: Current = Depends(current)) -> Current:
        if not cur.roles & set(roles):
            raise HTTPException(403, "Your role does not allow this action.")
        return cur
    return dep


doctor = _require("doctor")
admin = _require("admin")
operations = _require("admin", "technical")


def active_doctor(cur: Current = Depends(doctor)) -> Current:
    """Starting new clinical work needs an active subscription.

    Reading, finishing open consultations and exporting never do.
    """
    if cur.subscription_status != "active":
        raise HTTPException(403, "This clinic's subscription is suspended. You can still read records, finish open "
                                 "consultations and export data, but not start new ones.")
    return cur


def get_or_404(db: Session, model, id_: str, label: str = "Record"):
    """Loads by query rather than Session.get, so the clinic filter always applies."""
    row = db.scalar(select(model).where(model.id == id_))
    if row is None:
        raise HTTPException(404, f"{label} not found.")
    return row
