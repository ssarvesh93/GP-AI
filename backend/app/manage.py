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
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import func, select, text

from .audit import record
from .clinical import areas
from .clinics import add_clinic
from .config import BACKEND_DIR, get_settings
from .db import Base, SessionLocal, engine
from .models import Clinic, Membership, User
from .notice import write_notice
from .security import issue_link


KEEP_BEFORE_UPDATE = 10  # automatic copies; those you make yourself are never removed


def _config() -> Config:
    return Config(str(BACKEND_DIR / "alembic.ini"))


def schema() -> tuple[str | None, str]:
    """The database's own version, and the one this copy of GP-AI needs."""
    with engine.connect() as conn:
        now = MigrationContext.configure(conn).get_current_revision()
    return now, ScriptDirectory.from_config(_config()).get_current_head()


def migrate() -> None:
    command.upgrade(_config(), "head")


def update(args=None) -> None:
    """Brings the database up to date. An existing one is copied first and put back if anything goes wrong."""
    now, wanted = schema()
    known = {r.revision for r in ScriptDirectory.from_config(_config()).walk_revisions()}
    if now and now not in known:
        sys.exit("This database was last used by a newer version of GP-AI, so nothing was changed. Get the latest version with: git pull")
    if now != wanted:
        copy = None
        if now and get_settings().database_url.startswith("sqlite:///"):
            print("Updating the database. Your records are copied first.")
            copy = backup(tag="before-update")
        try:
            migrate()
            _check()
        except Exception as e:  # whatever went wrong, the doctor's records come first
            if copy:
                engine.dispose()
                _put_back(copy, files=False)
                sys.exit(f"The database could not be updated ({type(e).__name__}), so it was put back exactly as it was. "
                         "Go back to the version before with: python start.py --undo-update")
            raise
    with SessionLocal() as db:
        if added := areas.fill_in(db):
            print(f"Added {added} earlier consultations to the area monitor, without names.")


def _check() -> None:
    """A quick test that the updated database is whole and that every table can be read."""
    with engine.connect() as conn:
        if conn.dialect.name == "sqlite":
            if conn.execute(text("PRAGMA quick_check")).scalar() != "ok" or conn.execute(text("PRAGMA foreign_key_check")).first():
                raise RuntimeError("damaged")
        for table in Base.metadata.sorted_tables:
            conn.execute(select(*table.c).limit(1)).all()


def downgrade(args) -> None:
    """Used by start.py --undo-update. Everything the older version knows about is kept; what only the newer one stored is removed."""
    now, _ = schema()
    if now == args.revision:
        return
    if get_settings().database_url.startswith("sqlite:///"):
        backup(tag="before-undo")
    command.downgrade(_config(), args.revision)


def notice(args) -> None:
    write_notice(args.text or "")
    print("Every open screen shows this within a minute." if args.text else "The notice was removed.")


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


def backup(args=None, tag: str = "") -> Path:
    db_path, storage = _paths()
    folder = storage.parent / "backups"
    folder.mkdir(exist_ok=True)
    target = folder / f"gpai-{datetime.now():%Y%m%d-%H%M%S}{'-' + tag if tag else ''}.zip"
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
    if tag:
        for old in sorted(folder.glob(f"gpai-*-{tag}.zip"))[:-KEEP_BEFORE_UPDATE]:
            old.unlink()
    print(f"Backup saved to {target}\nKeep ENCRYPTION_KEYS somewhere safe as well. Without it, a backup cannot be read.")
    return target


def restore(args) -> None:
    _put_back(Path(args.file).resolve())
    update()
    print("Restore complete. Start the application again.")


def _put_back(source: Path, files: bool = True) -> None:
    """Replaces the database, and with `files` the stored reports and recordings, by those in a backup."""
    db_path, storage = _paths()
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
        if files and db_path.exists():
            backup()  # keep the current data before replacing it
        for suffix in ("-wal", "-shm"):
            Path(str(db_path) + suffix).unlink(missing_ok=True)
        shutil.copy(Path(tmp) / "gpai.db", db_path)
        if not files:
            return
        if storage.exists():
            shutil.rmtree(storage)
        if (Path(tmp) / "storage").exists():
            shutil.copytree(Path(tmp) / "storage", storage)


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
    sub.add_parser("migrate", help="create the database, or copy it and then update it").set_defaults(run=update)
    sub.add_parser("schema", help="show the version of the database").set_defaults(run=lambda a: print(schema()[0] or ""))
    d = sub.add_parser("downgrade", help="take the database back to an earlier version (used by start.py --undo-update)")
    d.add_argument("revision")
    d.set_defaults(run=downgrade)
    n = sub.add_parser("notice", help='show a line to every doctor, such as "GP-AI restarts at 9 pm". Without text: remove it')
    n.add_argument("text", nargs="?")
    n.set_defaults(run=notice)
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
