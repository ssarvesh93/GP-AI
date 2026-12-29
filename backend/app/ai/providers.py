"""Provider adapters. Clinical code depends only on `Provider`; adding a vendor means adding one class here."""
import base64
from typing import Protocol

import httpx
from pydantic import BaseModel, ValidationError

from .. import credit
from ..config import get_settings
from .builtin import BuiltinProvider
from .prompts import SYSTEM, user_prompt


class ProviderError(Exception):
    """Carries a message that is safe to show to the doctor. Never includes case data."""


class Provider(Protocol):
    name: str
    model: str

    def run(self, task: str, context: dict, passages: list[dict], schema: type[BaseModel], request_id: str,
            images: list[bytes]) -> BaseModel: ...


class SarvamProvider:
    """Sarvam AI chat completions with a JSON schema. https://docs.sarvam.ai

    sarvam-105b reads text only, so pictures of reports go to a model on the same service, and the same key, that can see."""
    name = "sarvam"
    url = "https://api.sarvam.ai/v1/chat/completions"
    vision_url = "https://api.sarvam.ai/v2/chat/completions"

    def __init__(self):
        cfg = get_settings()
        if not cfg.sarvam_api_key:
            raise ProviderError("SARVAM_API_KEY is not set in backend/.env.")
        self.model, self._key, self._timeout = cfg.sarvam_model, cfg.sarvam_api_key, cfg.ai_timeout_seconds

    def run(self, task, context, passages, schema, request_id, images=()):
        question, url, extra = user_prompt(task, context, passages), self.url, {"reasoning_effort": "low"}
        if images:
            self.model, url, extra = get_settings().sarvam_vision_model, self.vision_url, {"temperature": 0.1}
            question = [{"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + base64.b64encode(i).decode()}}
                        for i in images] + [{"type": "text", "text": question}]
        body = {
            "model": self.model, "max_tokens": 12000, **extra,
            "messages": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": question}],
            "response_format": {"type": "json_schema", "json_schema": {
                "name": schema.__name__, "strict": True, "schema": schema.model_json_schema()}},
        }
        for attempt in (1, 2):
            try:
                r = httpx.post(url, json=body, timeout=self._timeout, headers={"api-subscription-key": self._key})
            except httpx.TimeoutException:
                raise ProviderError("The AI service took too long to respond.") from None
            except httpx.HTTPError:
                raise ProviderError("The AI service could not be reached.") from None
            if r.status_code in (429, 500, 502, 503) and attempt == 1:
                continue
            if r.status_code == 400 and attempt == 1:
                body["max_tokens"] = 4096  # the most that Sarvam's Starter plan allows in one answer
                continue
            break
        if r.status_code in (401, 403):
            raise ProviderError("The AI service rejected the API key.")
        if credit.sarvam_refused(r):
            credit.report("sarvam", True)
            raise ProviderError(credit.MESSAGE)
        if r.status_code == 429:
            raise ProviderError("The AI service is busy. Try again shortly.")
        if r.status_code != 200:
            raise ProviderError(f"The AI service returned an error ({r.status_code}).")
        credit.report("sarvam", False)
        try:
            choice = r.json()["choices"][0]
            if choice.get("finish_reason") == "length":
                raise ProviderError("The AI response was cut short.")
            return schema.model_validate_json(choice["message"]["content"] or "")
        except (ValidationError, KeyError, IndexError, TypeError, ValueError):
            raise ProviderError("The AI response did not match the required format, so it was discarded.") from None


class AnthropicProvider:
    """Claude through the official SDK, with structured outputs."""
    name = "anthropic"

    def __init__(self):
        import anthropic
        cfg = get_settings()
        if not cfg.anthropic_api_key:
            raise ProviderError("ANTHROPIC_API_KEY is not set in backend/.env.")
        self.model = cfg.anthropic_model
        self._sdk = anthropic
        self._client = anthropic.Anthropic(api_key=cfg.anthropic_api_key, timeout=cfg.ai_timeout_seconds, max_retries=1)

    def run(self, task, context, passages, schema, request_id, images=()):
        sdk = self._sdk
        content = [{"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": base64.b64encode(i).decode()}} for i in images]
        try:
            # If the model's safety filter declines, the API retries on a suitable fallback model.
            r = self._client.beta.messages.parse(
                betas=["server-side-fallback-2026-07-01"], fallbacks="default",
                model=self.model, max_tokens=16000, system=SYSTEM, output_config={"effort": "medium"},
                messages=[{"role": "user", "content": [*content, {"type": "text", "text": user_prompt(task, context, passages)}]}],
                output_format=schema, metadata={"user_id": request_id})
        except sdk.AuthenticationError:
            raise ProviderError("The AI service rejected the API key.") from None
        except (sdk.PaymentRequiredError, sdk.EnforcedSpendLimitReachedError, sdk.ContractSpendLimitReachedError):
            credit.report("anthropic", True)
            raise ProviderError(credit.MESSAGE) from None
        except sdk.RateLimitError:
            raise ProviderError("The AI service is busy. Try again shortly.") from None
        except sdk.APITimeoutError:
            raise ProviderError("The AI service took too long to respond.") from None
        except sdk.APIConnectionError:
            raise ProviderError("The AI service could not be reached.") from None
        except sdk.APIStatusError as e:
            raise ProviderError(f"The AI service returned an error ({e.status_code}).") from None
        except ValueError:  # includes pydantic.ValidationError and JSON errors
            raise ProviderError("The AI response did not match the required format, so it was discarded.") from None
        credit.report("anthropic", False)
        if r.stop_reason == "refusal":
            raise ProviderError("The AI service declined this request.")
        if r.stop_reason != "end_turn" or r.parsed_output is None:
            raise ProviderError("The AI response was incomplete, so it was discarded.")
        self.model = r.model  # record the model that actually answered
        return r.parsed_output


def get_provider() -> Provider:
    name = get_settings().ai_provider
    providers = {"builtin": BuiltinProvider, "sarvam": SarvamProvider, "anthropic": AnthropicProvider}
    if name not in providers:
        raise ProviderError(f"Unknown AI_PROVIDER '{name}'. Use builtin, sarvam or anthropic.")
    return providers[name]()
