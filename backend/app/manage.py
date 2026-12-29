"""Command-line tasks. Run from the backend folder: python -m app.manage <command>"""
import argparse
import shutil
import sqlite3
import sys
import tempfile
import zipfile
from datetime import datetime
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import func, select

from .audit import record
from .clinics import add_clinic
from .config import BACKEND_DIR, get_settings
from .db import SessionLocal
from .models import Clinic, Membership, User
from .security import issue_link


def migrate() -> None:
    command.upgrade(Config(str(BACKEND_DIR / "alembic.ini")), "head")


def create_clinic(args) -> None:
    email = args.email.strip().lower()
    with SessionLocal() as db:
        clinic = add_clinic(db, args.name)
        user = db.scalar(select(User).where(User.email == email))
        if not user:
            user = User(email=email, name=args.owner)
            db.add(user)
            db.flush()
        roles = ["admin", "doctor"] if args.doctor else ["admin"]
        db.add(Membership(user_id=user.id, clinic_id=clinic.id, roles=roles))
        link = None if user.password_hash else issue_link(db, user, "invite", hours=72)
        db.commit()
    print(f"Created {args.name}.")
    print(f"Open this link within 72 hours to set the password:\n  {link}" if link else "Sign in with your existing password.")


def verify_doctor(args) -> None:
    """For the person who runs GP-AI, after checking the number with the medical council."""
    with SessionLocal() as db:
        found = db.scalars(select(Membership).join(User, User.id == Membership.user_id)
                           .where(User.email == args.email.strip().lower(), Membership.registration_no != "")).all()
        if not found:
            sys.exit("No doctor with that email has a registration number.")
        for m in found:
            m.registration_verified = True
            record(db, "user.registration_checked", actor="Setup command", clinic_id=m.clinic_id, entity="user", entity_id=m.user_id)
        db.commit()
    print("Registration marked as checked.")


def _paths():
    cfg = get_settings()
    if not cfg.database_url.startswith("sqlite:///"):
        sys.exit("For PostgreSQL use pg_dump and pg_restore, and copy the storage folder. See docs/OPERATIONS.md.")
    return Path(cfg.database_url.removeprefix("sqlite:///")), cfg.storage_dir


def backup(args=None) -> Path:
    db_path, storage = _paths()
    folder = storage.parent / "backups"
    folder.mkdir(exist_ok=True)
    target = folder / f"gpai-{datetime.now():%Y%m%d-%H%M%S}.zip"
    with tempfile.TemporaryDirectory() as tmp:
        copy = Path(tmp) / "gpai.db"
        src, dst = sqlite3.connect(db_path), sqlite3.connect(copy)
        src.backup(dst)  # consistent even while the app is running
        src.close()
        dst.close()
        with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as z:
            z.write(copy, "gpai.db")
            for f in storage.rglob("*") if storage.exists() else []:
                if f.is_file():
                    z.write(f, "storage/" + f.relative_to(storage).as_posix())
    print(f"Backup saved to {target}\nKeep ENCRYPTION_KEYS somewhere safe as well. Without it, a backup cannot be read.")
    return target


def restore(args) -> None:
    db_path, storage = _paths()
    source = Path(args.file).resolve()
    with tempfile.TemporaryDirectory() as tmp:
        with zipfile.ZipFile(source) as z:
            if z.testzip() or "gpai.db" not in z.namelist():
                sys.exit("This is not a readable GP-AI backup.")
            z.extractall(tmp)
        check = sqlite3.connect(Path(tmp) / "gpai.db")
        ok = check.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        check.close()
        if not ok:
            sys.exit("The database in this backup is damaged. Nothing was changed.")
        if db_path.exists():
            backup()  # keep the current data before replacing it
        for suffix in ("-wal", "-shm"):
            Path(str(db_path) + suffix).unlink(missing_ok=True)
        shutil.copy(Path(tmp) / "gpai.db", db_path)
        if storage.exists():
            shutil.rmtree(storage)
        if (Path(tmp) / "storage").exists():
            shutil.copytree(Path(tmp) / "storage", storage)
    migrate()
    print("Restore complete. Start the application again.")


def seed_demo(args=None) -> None:
    if get_settings().is_production:
        sys.exit("Demo data cannot be added in production.")
    with SessionLocal() as db:
        if db.scalar(select(func.count()).select_from(Clinic)):
            print("The database already has data, so no demo data was added.")
            return
    from .demo import seed
    seed()


def main() -> None:
    p = argparse.ArgumentParser(prog="python -m app.manage", description=__doc__)
    sub = p.add_subparsers(dest="command", required=True)
    sub.add_parser("migrate", help="create or update the database").set_defaults(run=lambda a: migrate())
    sub.add_parser("seed-demo", help="add fictional clinics and patients to an empty database").set_defaults(run=seed_demo)
    c = sub.add_parser("create-clinic", help="add a clinic and its first administrator")
    c.add_argument("--name", required=True)
    c.add_argument("--owner", required=True, help="administrator's full name")
    c.add_argument("--email", required=True)
    c.add_argument("--doctor", action="store_true", help="the administrator also sees patients")
    c.set_defaults(run=create_clinic)
    v = sub.add_parser("verify-doctor", help="mark a doctor's registration number as checked with the medical council")
    v.add_argument("--email", required=True)
    v.set_defaults(run=verify_doctor)
    sub.add_parser("backup", help="save the local database and reports to backend/backups").set_defaults(run=backup)
    r = sub.add_parser("restore", help="replace local data with a backup (stop the app first)")
    r.add_argument("file")
    r.set_defaults(run=restore)
    args = p.parse_args()
    args.run(args)


if __name__ == "__main__":
    main()
