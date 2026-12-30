"""Outgoing messages. Separate from the AI gateway, which never sees contact details."""
import logging
import smtplib
import threading
import time as clock
from datetime import timedelta
from email.message import EmailMessage

from sqlalchemy import select, update
from sqlalchemy.orm import Session
from zoneinfo import ZoneInfo

from .audit import record
from .config import get_settings
from .db import SessionLocal, set_clinic, utcnow
from .models import Clinic, Message, Patient

log = logging.getLogger("gpai.messaging")
TEMPLATE, TEMPLATE_VERSION = "follow_up_reminder", "1"
MAX_ATTEMPTS = 3


WRONG_LOGIN = "The mail server did not accept the clinic's email login. Ask the person who runs GP-AI to check SMTP_USERNAME and SMTP_PASSWORD."


class DeliveryError(Exception):
    pass


def reminder_text(clinic: Clinic, day) -> str:
    """No name, symptom, diagnosis or medicine: a preview on a locked phone must reveal nothing clinical."""
    phone = f" Call {clinic.phone} to change it." if clinic.phone else ""
    return f"Reminder: you have an appointment at {clinic.name} on {day.day} {day:%B %Y}.{phone}"


def _send_email(to: str, subject: str, body: str) -> None:
    cfg = get_settings()
    if not cfg.smtp_host or not cfg.smtp_from:
        raise DeliveryError("Email is not configured. Set the SMTP values in backend/.env.")
    msg = EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = cfg.smtp_from, to, subject
    msg.set_content(body)
    try:
        with smtplib.SMTP(cfg.smtp_host, cfg.smtp_port, timeout=20) as s:
            s.starttls()
            if cfg.smtp_username:
                s.login(cfg.smtp_username, cfg.smtp_password)
            s.send_message(msg)
    except smtplib.SMTPAuthenticationError:
        raise DeliveryError(WRONG_LOGIN) from None
    except smtplib.SMTPRecipientsRefused:
        raise DeliveryError("The mail server did not accept the patient's email address. Check it with the patient.") from None
    except (OSError, smtplib.SMTPException) as e:
        raise DeliveryError(f"Email could not be sent ({type(e).__name__}).") from None


def _not_connected(channel):
    def send(to, subject, body):
        raise DeliveryError(f"No {channel} provider is connected yet.")
    return send


# SMS and WhatsApp need a provider and approved templates first (SRS TBD-11).
CHANNELS = {"email": _send_email, "sms": _not_connected("SMS"), "whatsapp": _not_connected("WhatsApp")}


def channel_problem(channel: str) -> str:
    """Why nothing would really arrive on this channel now, and what helps. Empty when it is ready."""
    cfg = get_settings()
    if channel != "email":
        return f"{'WhatsApp' if channel == 'whatsapp' else 'SMS'} is not connected to GP-AI yet. Use email, or call the patient."
    if cfg.messaging_mode != "live":
        return "Email is not switched on, so nothing is really sent. Ask the person who runs GP-AI to fill in the email settings and set MESSAGING_MODE=live."
    if not cfg.smtp_host or not cfg.smtp_from:
        return "The email settings are not complete. Ask the person who runs GP-AI to fill in the SMTP values in backend/.env."
    return ""


_works: dict[tuple, float] = {}


def test_email() -> str:
    """Signs in to the mail server without sending anything, so that the doctor hears of a problem now and not after the patient has left."""
    cfg = get_settings()
    key = (cfg.smtp_host, cfg.smtp_port, cfg.smtp_username, cfg.smtp_password)
    if clock.monotonic() - _works.get(key, -1e9) < 600:
        return ""
    try:
        with smtplib.SMTP(cfg.smtp_host, cfg.smtp_port, timeout=10) as s:
            s.starttls()
            if cfg.smtp_username:
                s.login(cfg.smtp_username, cfg.smtp_password)
    except smtplib.SMTPAuthenticationError:
        return WRONG_LOGIN
    except (OSError, smtplib.SMTPException):
        return "The mail server does not answer. Check the internet connection of the computer that runs GP-AI, and SMTP_HOST and SMTP_PORT in backend/.env."
    _works[key] = clock.monotonic()
    return ""


def hidden(contact: str | None) -> str:
    """Enough of an address or a number to recognise it, on a screen that the patient may see."""
    if not contact:
        return ""
    if "@" in contact:
        name, _, place = contact.partition("@")
        return f"{name[:2]}•••@{place}"
    return f"•••{contact[-3:]}"


def reminder_options(patient: Patient) -> list[dict]:
    """The patient's saved contact details and permissions, with what each channel still needs. Nothing here goes to an AI."""
    return [{"channel": c, "to": hidden(patient.email if c == "email" else patient.phone), "allowed": bool((patient.contact_permissions or {}).get(c)),
             "preferred": patient.preferred_channel == c, "problem": channel_problem(c)} for c in ("email", "whatsapp", "sms")]


def send_account_link(to: str, subject: str, link: str) -> None:
    """Password links. In local development the link is printed in the backend terminal."""
    cfg = get_settings()
    if cfg.messaging_mode == "live" and cfg.smtp_host:
        try:
            _send_email(to, subject, f"{subject}:\n\n{link}\n\nThis link works once. If you did not ask for it, ignore this email.")
            return
        except DeliveryError as e:
            log.error("Account email failed: %s", e)
    if not cfg.is_production:
        print(f"\n[GP-AI] {subject}\n        {link}\n", flush=True)


def deliver(db: Session, m: Message) -> None:
    claimed = db.execute(update(Message).where(Message.id == m.id, Message.status == "scheduled")
                         .values(status="sending", attempts=Message.attempts + 1)
                         .execution_options(synchronize_session=False)).rowcount
    db.commit()
    if not claimed:
        return
    db.refresh(m)
    patient = db.scalar(select(Patient).where(Patient.id == m.patient_id))
    if not (patient.contact_permissions or {}).get(m.channel):
        m.status, m.error = "cancelled", "The patient's permission for this channel was withdrawn."
    elif get_settings().messaging_mode != "live":
        m.status, m.sent_at, m.error = "simulated", utcnow(), ""
    else:
        try:
            CHANNELS[m.channel](m.recipient, "Appointment reminder", m.body)
            m.status, m.sent_at, m.error = "sent", utcnow(), ""
        except DeliveryError as e:
            m.error = str(e)
            m.status = "failed" if m.attempts >= MAX_ATTEMPTS or "connected" in m.error or "configured" in m.error else "scheduled"
            m.send_at = utcnow() + timedelta(minutes=10 * m.attempts)
    record(db, "message.delivery", entity="message", entity_id=m.id, actor="Reminder service",
           outcome="ok" if m.status in ("sent", "simulated") else m.status, detail={"channel": m.channel, "attempt": m.attempts})
    db.commit()


def send_due() -> None:
    with SessionLocal() as db:
        clinic_ids = db.scalars(select(Clinic.id)).all()
    for clinic_id in clinic_ids:
        with SessionLocal() as db:
            set_clinic(db, clinic_id)
            for m in db.scalars(select(Message).where(Message.status == "scheduled", Message.send_at <= utcnow()).limit(50)).all():
                deliver(db, m)


def clinic_today(clinic: Clinic):
    return utcnow().astimezone(ZoneInfo(clinic.timezone)).date()


class Scheduler:
    """Checks for due reminders once a minute while the server runs."""

    def __init__(self):
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)

    def _run(self):
        while not self._stop.wait(60):
            try:
                send_due()
            except Exception as e:
                log.error("Reminder run failed: %s", type(e).__name__)

    def start(self):
        self._thread.start()

    def stop(self):
        self._stop.set()
