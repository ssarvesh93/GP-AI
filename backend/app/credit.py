"""Remembers when an AI service has refused a request because its credit is used up, so that every screen can say so.

Requests are still sent while the credit is used up. A refusal costs nothing, and the first success clears the notice.
"""
import logging

from .config import get_settings

log = logging.getLogger("gpai.credit")
MESSAGE = "The AI credit is used up, so AI features cannot be used now. The person who runs GP-AI needs to add credit."
WHERE = {"sarvam": "https://dashboard.sarvam.ai, Settings, Billing", "anthropic": "https://platform.claude.com, Billing"}
_used_up: set[str] = set()


def report(service: str, used_up: bool) -> None:
    if used_up and service not in _used_up:
        log.error("The %s credit is used up. Add credit at %s. AI features start working again without a restart.", service, WHERE[service])
        _used_up.add(service)
    elif not used_up:
        _used_up.discard(service)


def sarvam_refused(response) -> bool:
    """402 is Sarvam's answer for an empty balance. A seat that has spent its own budget gets 429 with its own code."""
    try:
        code = response.json()["error"]["code"]
    except (ValueError, KeyError, TypeError):
        code = ""
    return response.status_code == 402 or code in ("insufficient_quota_error", "seat_budget_exhausted_error")


def unavailable() -> str:
    """What cannot be used now: "all", "text" (suggestions and summaries), "speech", or an empty string."""
    provider = get_settings().ai_provider
    text, sound = provider in _used_up, provider != "builtin" and "sarvam" in _used_up
    return "all" if text and sound else "text" if text else "speech" if sound else ""
