"""Database engine, sessions, shared column types and clinic isolation."""
import json
import uuid
from datetime import datetime, timezone

from sqlalchemy import DateTime, ForeignKey, String, Text, create_engine, event, text
from sqlalchemy.orm import (DeclarativeBase, Mapped, ORMExecuteState, Session, declared_attr, mapped_column,
                            sessionmaker, with_loader_criteria)
from sqlalchemy.types import TypeDecorator

from .config import get_settings
from .crypto import decrypt_text, encrypt_text


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def new_id() -> str:
    return uuid.uuid4().hex


class UTCDateTime(TypeDecorator):
    """Stores UTC and always returns timezone-aware values, on SQLite too."""
    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        if value.tzinfo is None:
            raise ValueError("Naive datetimes are not allowed")
        return value.astimezone(timezone.utc)

    def process_result_value(self, value, dialect):
        if value is None:
            return None
        return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


class EncryptedText(TypeDecorator):
    impl = Text
    cache_ok = True

    def process_bind_param(self, value, dialect):
        return encrypt_text(value) if value else None

    def process_result_value(self, value, dialect):
        return decrypt_text(value) if value else None


class JSONText(TypeDecorator):
    """Portable JSON column."""
    impl = Text
    cache_ok = True

    def process_bind_param(self, value, dialect):
        return None if value is None else json.dumps(value, default=str)

    def process_result_value(self, value, dialect):
        return None if value is None else json.loads(value)


class Base(DeclarativeBase):
    type_annotation_map = {datetime: UTCDateTime}


class ClinicOwned:
    """Mixin for clinical records. Queries are filtered to the active clinic automatically."""

    @declared_attr
    def clinic_id(cls) -> Mapped[str]:
        return mapped_column(String(32), ForeignKey("clinics.id"), index=True)


settings = get_settings()
_is_sqlite = settings.database_url.startswith("sqlite")
engine = create_engine(
    settings.database_url, pool_pre_ping=True,
    connect_args={"check_same_thread": False, "timeout": 15} if _is_sqlite else {},
)

if _is_sqlite:
    @event.listens_for(engine, "connect")
    def _sqlite_pragmas(conn, _):
        cur = conn.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        cur.execute("PRAGMA journal_mode=WAL")
        cur.close()

SessionLocal = sessionmaker(engine, expire_on_commit=False)


class ClinicIsolationError(RuntimeError):
    pass


def set_clinic(db: Session, clinic_id: str | None) -> None:
    """Bind this database session to one clinic (or to none)."""
    db.info["clinic_id"] = clinic_id
    if not _is_sqlite and db.in_transaction():
        _apply_rls(db.connection(), clinic_id)


def _apply_rls(conn, clinic_id):
    conn.execute(text("SELECT set_config('app.clinic_id', :c, true)"), {"c": clinic_id or ""})


@event.listens_for(Session, "after_begin")
def _begin(session, transaction, connection):
    if connection.dialect.name == "postgresql":
        _apply_rls(connection, session.info.get("clinic_id"))


@event.listens_for(Session, "do_orm_execute")
def _filter_by_clinic(state: ORMExecuteState):
    if state.is_column_load or state.is_relationship_load:
        return
    if not (state.is_select or state.is_update or state.is_delete):
        return
    # With no active clinic the filter matches nothing: isolation fails closed.
    clinic_id = state.session.info.get("clinic_id") or ""
    state.statement = state.statement.options(
        with_loader_criteria(ClinicOwned, lambda cls: cls.clinic_id == clinic_id, include_aliases=True))


@event.listens_for(Session, "before_flush")
def _guard_writes(session, *_):
    active = session.info.get("clinic_id")
    for obj in list(session.new) + list(session.dirty) + list(session.deleted):
        if isinstance(obj, ClinicOwned):
            if obj in session.new and obj.clinic_id is None:
                obj.clinic_id = active
            if not active or obj.clinic_id != active:
                raise ClinicIsolationError("Record does not belong to the active clinic")
