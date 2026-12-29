"""One line shown to everybody, for example before planned work. Kept in a file, so it needs no sign-in and survives a restart."""
from .config import get_settings


def _file():
    return get_settings().storage_dir.parent / "notice.txt"


def read_notice() -> str:
    try:
        return _file().read_text(encoding="utf-8").strip()[:300]
    except OSError:
        return ""


def write_notice(text: str) -> None:
    if text.strip():
        _file().write_text(text.strip()[:300], encoding="utf-8")
    else:
        _file().unlink(missing_ok=True)
