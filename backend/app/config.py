"""Settings, read from backend/.env or the environment. Secrets never live in code."""
from functools import lru_cache
from pathlib import Path

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent
DEV_SECRET = "local-development-only-change-me"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=BACKEND_DIR / ".env", extra="ignore", env_ignore_empty=True)

    environment: str = "development"  # development | production
    database_url: str = f"sqlite:///{(BACKEND_DIR / 'gpai.db').as_posix()}"
    storage_dir: Path = BACKEND_DIR / "storage"
    app_url: str = "http://localhost:3000"

    # Encrypts contact details, ABHA identifiers, MFA secrets and uploaded files.
    # Comma-separated; the first key encrypts, all keys can decrypt (rotation).
    encryption_keys: str = DEV_SECRET

    require_mfa: bool = False  # always on in production
    session_idle_minutes: int = 30
    open_registration: bool | None = None  # doctors may register a new clinic; off in production unless set
    session_max_hours: int = 12

    # AI provider: builtin (no key, demonstration content) | sarvam | anthropic
    ai_provider: str = "builtin"
    ai_timeout_seconds: float = 60
    sarvam_api_key: str = ""
    sarvam_model: str = "sarvam-105b"
    sarvam_vision_model: str = "gemma4"  # reads photos and scans; sarvam-105b reads text only
    sarvam_speech_model: str = "saaras:v4"
    anthropic_api_key: str = ""
    anthropic_model: str = "claude-opus-5-6"

    # Drug data: demo (small, unvalidated) | none (every check reports "not checked")
    drug_data_source: str = "demo"

    # Messaging: simulate (nothing leaves the computer) | live
    messaging_mode: str = "simulate"
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_username: str = ""
    smtp_password: str = ""
    smtp_from: str = ""

    max_upload_mb: int = 10

    # Photos and scanned pages are sent to the AI as pictures, with whatever is printed on them. false: only typed-text reports are read.
    ai_read_images: bool = True

    # Turns off one feature without a new version, for example while a fault is being fixed. Comma-separated names from FEATURES.
    features_off: str = ""

    @property
    def is_production(self) -> bool:
        return self.environment == "production"

    @property
    def registration_open(self) -> bool:
        return not self.is_production if self.open_registration is None else self.open_registration

    @property
    def mfa_required(self) -> bool:
        return self.is_production or self.require_mfa

    @model_validator(mode="after")
    def _known_features(self):
        unknown = {f.strip() for f in self.features_off.split(",") if f.strip()} - set(FEATURES)
        if unknown:
            raise ValueError(f"FEATURES_OFF has an unknown name: {', '.join(sorted(unknown))}. Use: {', '.join(FEATURES)}.")
        return self

    @model_validator(mode="after")
    def _safe_production(self):
        if self.is_production:
            if DEV_SECRET in self.encryption_keys:
                raise ValueError("Set ENCRYPTION_KEYS to a strong secret before running in production.")
            if self.database_url.startswith("sqlite"):
                raise ValueError("SQLite is for local development only. Set DATABASE_URL to PostgreSQL.")
        return self


FEATURES = ("listening", "spoken_values", "report_reading", "mismatch_check", "area_monitor", "continuous_questions", "spoken_medicines", "drishti")


def feature_on(name: str) -> bool:
    return name not in {f.strip() for f in get_settings().features_off.split(",")}


@lru_cache
def get_settings() -> Settings:
    return Settings()
