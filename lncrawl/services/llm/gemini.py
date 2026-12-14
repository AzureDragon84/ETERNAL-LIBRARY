"""Gemini through the native `generateContent` endpoint.

The key travels in `x-goog-api-key`, not as a Bearer token: the
OpenAI-compatible layer rejects `AQ.`-prefixed keys, while the native endpoint
takes them. Google AI Studio issues only `AQ.Ab…` keys now, so the key store
keeps that form alone.

Only the system instruction, the user text and the generation config are sent.
Usage comes from `usageMetadata`, so the ledger later records real tokens rather
than the local estimate.
"""

from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Any, Dict, List, Optional, Tuple

import httpx

from .models import get as get_model

BASE_URL = "https://generativelanguage.googleapis.com/v1beta"


class LLMError(Exception):
    """Base class for provider failures."""


class AuthError(LLMError):
    """The key is missing, invalid, or not allowed to use the model."""


class ModelError(LLMError):
    """The model does not exist or this key cannot use it."""


class RequestError(LLMError):
    """The provider rejected the request; retrying it cannot help."""


class QuotaError(LLMError):
    """The project is out of quota; try another unit or wait.

    `permanent` marks a quota that cannot come back before the daily reset, for
    example a project whose limit for the region Google routed us to is zero.
    Waiting a minute for such a project only wastes a request.
    """

    def __init__(
        self, message: str, retry_after: float = 60.0, permanent: bool = False
    ) -> None:
        super().__init__(message)
        self.retry_after = max(1.0, float(retry_after))
        self.permanent = bool(permanent)


class ProviderError(LLMError):
    """A transient provider/model failure."""


class RateLimitedError(LLMError):
    """Every project is rate capped for longer than the caller will wait.

    Raised instead of sleeping: a chapter translation that would sit out a
    per-minute window is better reported to the reader, who can press the
    button again, than left at 0% for minutes.
    """


@dataclass
class ChatResult:
    text: str
    model: str
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    thought_tokens: int = 0
    finish_reason: str = ""


def endpoint(model: str, base_url: str = BASE_URL) -> str:
    return f"{base_url.rstrip('/')}/models/{model}:generateContent"


def payload_for(
    model: str,
    system: str,
    prompt: str,
    *,
    max_tokens: int = 16000,
    temperature: float = 0.3,
    thinking_budget: Optional[int] = None,
) -> Dict[str, Any]:
    """The exact request body, split out so it can be checked offline."""
    generation: Dict[str, Any] = {
        "temperature": float(temperature),
        "maxOutputTokens": int(max_tokens),
    }
    spec = get_model(model)
    if thinking_budget is None and spec is not None and spec.thinking and spec.thinking_budget_zero:
        # Translation and summaries do not need hidden reasoning; without this the
        # thinking tokens count against TPM and produce nothing usable. Some models
        # reject a zero budget, so they opt out and keep the provider default.
        thinking_budget = 0
    if thinking_budget is not None:
        generation["thinkingConfig"] = {"thinkingBudget": int(thinking_budget)}

    payload: Dict[str, Any] = {
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": generation,
    }
    if (system or "").strip():
        payload["systemInstruction"] = {"parts": [{"text": system}]}
    return payload


def _error_message(response: httpx.Response) -> str:
    try:
        body = response.json()
    except Exception:
        return response.text[:200]
    error = body.get("error") or {}
    message = str(error.get("message") or "").strip()
    status = str(error.get("status") or "").strip()
    if message and status:
        return f"{message} ({status})"
    return message or response.text[:200]


# Used when the provider sends no usable wait, which happens on some 429s.
_DEFAULT_WAIT = 60.0
_RETRY_IN_RE = re.compile(r"retry in\s+([0-9]+(?:\.[0-9]+)?)\s*s", re.IGNORECASE)


def _seconds(value: Any) -> Optional[float]:
    """Read "57.3" or "57.3s" as seconds; None for anything else."""
    text = str(value or "").strip()
    if text.endswith("s"):
        text = text[:-1]
    try:
        number = float(text)
    except ValueError:
        return None
    return number if number > 0 else None


def _quota_reason(response: httpx.Response) -> Tuple[str, bool]:
    """The quota Google says we hit, and whether it is zero for this project.

    A limit value of "0" means the project has no allowance for the region the
    request went to. No amount of waiting fixes that before the daily reset, so
    the caller must park the project instead of retrying it.
    """
    try:
        error = response.json().get("error") or {}
    except Exception:
        return "", False
    for item in error.get("details") or []:
        if not isinstance(item, dict):
            continue
        meta = item.get("metadata") or {}
        if not isinstance(meta, dict) or not meta.get("quota_limit"):
            continue
        limit = str(meta.get("quota_limit"))
        value = str(meta.get("quota_limit_value") or "")
        location = str(meta.get("quota_location") or "")
        reason = f"{limit} = {value or '?'}"
        if location:
            reason += f", {location}"
        return reason, value == "0"
    return "", False


def _retry_after(response: httpx.Response) -> float:
    """Seconds to wait until the quota opens again.

    Gemini often sends no `retry-after` header and a useless `retryDelay`
    ("0s"/"1s") in the details, while the error message holds the real wait
    ("Please retry in 57.3s"). Read every place and keep the longest value, so
    a key is never asked again before Google is ready.
    """
    try:
        error = response.json().get("error") or {}
    except Exception:
        error = {}
    if not isinstance(error, dict):
        error = {}
    waits: List[Optional[float]] = [_seconds(response.headers.get("retry-after"))]
    for item in error.get("details") or []:
        if isinstance(item, dict):
            waits.append(_seconds(item.get("retryDelay")))
    for value in _RETRY_IN_RE.findall(str(error.get("message") or "")):
        waits.append(_seconds(value))
    found = [wait for wait in waits if wait is not None]
    return max(found) if found else _DEFAULT_WAIT


def generate(
    key: str,
    model: str,
    system: str,
    prompt: str,
    *,
    max_tokens: int = 16000,
    temperature: float = 0.3,
    timeout: float = 900.0,
    thinking_budget: Optional[int] = None,
    base_url: str = BASE_URL,
    transport: Optional[httpx.BaseTransport] = None,
) -> ChatResult:
    if not key:
        raise AuthError("No API key")

    try:
        with httpx.Client(
            timeout=httpx.Timeout(timeout, connect=30.0), transport=transport
        ) as client:
            response = client.post(
                endpoint(model, base_url),
                json=payload_for(
                    model,
                    system,
                    prompt,
                    max_tokens=max_tokens,
                    temperature=temperature,
                    thinking_budget=thinking_budget,
                ),
                headers={"x-goog-api-key": key, "Content-Type": "application/json"},
            )
    except httpx.TimeoutException as error:
        raise ProviderError(f"Timed out after {timeout:.0f}s") from error
    except httpx.HTTPError as error:
        raise ProviderError(f"Connection failed: {error}") from error

    if response.status_code in (401, 403):
        raise AuthError(f"Key rejected ({response.status_code}): {_error_message(response)}")
    if response.status_code == 404:
        raise ModelError(f"Model {model!r} is not available: {_error_message(response)}")
    if response.status_code == 429:
        wait = _retry_after(response)
        reason, permanent = _quota_reason(response)
        detail = f" ({reason})" if reason else ""
        raise QuotaError(f"Quota exhausted; retry in {wait:.0f}s{detail}", wait, permanent)
    if response.status_code >= 500:
        raise ProviderError(f"Provider error {response.status_code}: {_error_message(response)}")
    if response.status_code >= 400:
        message = _error_message(response)
        low = message.lower()
        if "api key" in low or "api_key" in low or "unauthenticated" in low:
            raise AuthError(message or f"Key rejected ({response.status_code})")
        if "not found" in low or "not supported" in low:
            raise ModelError(message)
        raise RequestError(message or f"Request rejected ({response.status_code})")

    try:
        body = response.json()
    except Exception as error:
        raise ProviderError("Malformed provider response") from error

    candidates = body.get("candidates") or []
    candidate = candidates[0] if candidates else {}
    parts = (candidate.get("content") or {}).get("parts") or []
    text = "".join(
        str(part.get("text") or "")
        for part in parts
        if isinstance(part, dict) and not part.get("thought")
    ).strip()
    finish = str(candidate.get("finishReason") or "")
    if not text:
        block = str((body.get("promptFeedback") or {}).get("blockReason") or "")
        reason = block or finish or "empty response"
        if block or finish in ("SAFETY", "RECITATION", "PROHIBITED_CONTENT", "BLOCKLIST"):
            raise RequestError(f"No text returned (blocked: {reason})")
        raise ProviderError(f"No text returned ({reason})")

    usage = body.get("usageMetadata") or {}
    prompt_tokens = int(usage.get("promptTokenCount") or 0)
    completion_tokens = int(usage.get("candidatesTokenCount") or 0)
    thought_tokens = int(usage.get("thoughtsTokenCount") or 0)
    total_tokens = int(
        usage.get("totalTokenCount") or prompt_tokens + completion_tokens + thought_tokens
    )
    return ChatResult(
        text=text,
        model=str(body.get("modelVersion") or model),
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        total_tokens=total_tokens,
        thought_tokens=thought_tokens,
        finish_reason=finish,
    )


def estimate_tokens(text: str) -> int:
    return max(1, len(text) // 4)
