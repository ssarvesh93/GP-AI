"""Application-level encryption.

Every value is stored as "<scheme>:<payload>", so a new algorithm (including a
post-quantum or hybrid scheme) can be added beside the current one and old values
stay readable while they are migrated.
"""
import base64
import hashlib
import hmac

from cryptography.fernet import Fernet, MultiFernet
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from .config import get_settings

SCHEME = "f1"  # Fernet: AES-128-CBC with HMAC-SHA256


def _derive(secret: str, purpose: bytes) -> bytes:
    return HKDF(algorithm=hashes.SHA256(), length=32, salt=b"gp-ai", info=purpose).derive(secret.encode())


def _secrets() -> list[str]:
    return [k.strip() for k in get_settings().encryption_keys.split(",") if k.strip()]


def _fernet() -> MultiFernet:
    return MultiFernet([Fernet(base64.urlsafe_b64encode(_derive(s, b"data"))) for s in _secrets()])


def encrypt_bytes(data: bytes) -> bytes:
    return f"{SCHEME}:".encode() + _fernet().encrypt(data)


def decrypt_bytes(data: bytes) -> bytes:
    scheme, _, payload = data.partition(b":")
    if scheme.decode() != SCHEME:
        raise ValueError("Unknown encryption scheme")
    return _fernet().decrypt(payload)


def encrypt_text(value: str) -> str:
    return encrypt_bytes(value.encode()).decode()


def decrypt_text(value: str) -> str:
    return decrypt_bytes(value.encode()).decode()


def lookup_hash(value: str) -> str:
    """Keyed hash that lets an encrypted identifier be searched by exact match.

    Uses the last key in the list, so adding a new key at the front for rotation
    does not change existing hashes.
    """
    return hmac.new(_derive(_secrets()[-1], b"lookup"), value.encode(), hashlib.sha256).hexdigest()


def sha256(value: bytes | str) -> str:
    return hashlib.sha256(value.encode() if isinstance(value, str) else value).hexdigest()
