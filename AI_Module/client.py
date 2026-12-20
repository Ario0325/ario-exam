"""Dependency-free client for the FreeModel (OpenAI-compatible) chat API.

Only ``urllib`` from the standard library is used, so the project gains no new
runtime dependency. The client is intentionally small and single-purpose:

* one JSON-mode call per request (``response_format={"type": "json_object"}``);
* bounded retries with ``Retry-After`` support for transient failures;
* typed ``AIError`` exceptions with Persian messages for teachers;
* no prompt/response logging and no API key ever leaving the Authorization header.
"""

import json
import re
import socket
import time
import urllib.error
import urllib.request
from dataclasses import dataclass

from django.conf import settings

from .exceptions import AIError

RETRYABLE_STATUSES = frozenset({429, 500, 502, 503, 504, 529})
MAX_RESPONSE_BYTES = 2 * 1024 * 1024

_MESSAGES = {
    "disabled": "دستیار هوش مصنوعی در حال حاضر غیرفعال است.",
    "not_configured": "کلید سرویس هوش مصنوعی تنظیم نشده است؛ مقدار AI_API_KEY را در فایل .env قرار بده.",
    "auth": "کلید سرویس هوش مصنوعی معتبر نیست یا منقضی شده است؛ مقدار AI_API_KEY را بررسی کن.",
    "quota": "اعتبار توکن سرویس هوش مصنوعی تمام شده است؛ پس از تمدید پلن دوباره تلاش کن.",
    "forbidden": "دسترسی این کلید به مدل انتخاب‌شده مجاز نیست؛ پلن سرویس یا AI_MODEL را بررسی کن.",
    "model_not_found": "مدل انتخاب‌شده در سرویس هوش مصنوعی در دسترس نیست؛ مقدار AI_MODEL را بررسی کن.",
    "rate_limit": "سرویس هوش مصنوعی شلوغ است؛ کمی بعد دوباره تلاش کن.",
    "too_long": "متن درخواست برای مدل طولانی است؛ درخواست را کوتاه‌تر بنویس.",
    "bad_request": "درخواست ارسالی به سرویس هوش مصنوعی نامعتبر بود.",
    "unavailable": "سرویس هوش مصنوعی موقتاً در دسترس نیست؛ کمی بعد دوباره تلاش کن.",
    "timeout": "پاسخ هوش مصنوعی بیش از حد طول کشید؛ دوباره تلاش کن.",
    "network": "ارتباط با سرویس هوش مصنوعی برقرار نشد؛ اتصال اینترنت را بررسی کن.",
    "bad_response": "پاسخ هوش مصنوعی قابل استفاده نبود؛ دوباره تلاش کن.",
    "truncated": "پاسخ هوش مصنوعی ناقص ماند؛ تعداد سؤال‌ها را کمتر کن یا دوباره تلاش کن.",
}


@dataclass(frozen=True)
class AIResult:
    """Parsed JSON object plus token accounting for one successful call."""

    data: dict
    model: str
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int
    cached_tokens: int
    latency_ms: int


def error_message(code):
    return _MESSAGES.get(code, _MESSAGES["bad_response"])


def _sleep(seconds):
    """Indirection so tests can assert backoff without waiting."""
    time.sleep(seconds)


def _as_int(value, default=0):
    if isinstance(value, bool):
        return default
    try:
        return max(0, int(value))
    except (TypeError, ValueError):
        return default


def is_configured():
    """True when AI is switched on and the three required settings are present."""
    return bool(
        getattr(settings, "AI_ENABLED", True)
        and str(getattr(settings, "AI_API_KEY", "") or "").strip()
        and str(getattr(settings, "AI_BASE_URL", "") or "").strip()
        and str(getattr(settings, "AI_MODEL", "") or "").strip()
    )


def _provider_error(raw):
    """Best-effort extraction of ``code``/``message`` from an error body."""
    try:
        parsed = json.loads(raw.decode("utf-8", errors="replace"))
    except (ValueError, AttributeError):
        return "", ""
    if not isinstance(parsed, dict):
        return "", ""
    error = parsed.get("error")
    if isinstance(error, dict):
        return str(error.get("code") or error.get("type") or ""), str(
            error.get("message") or ""
        )
    return "", ""


def _error_for_status(status, code, retry_after=0, detail=""):
    if status == 401:
        kind = "auth"
    elif status == 402:
        kind = "quota"
    elif status == 403:
        kind = "forbidden"
    elif status == 404:
        kind = "model_not_found"
    elif status == 429:
        kind = "rate_limit"
    elif status in {400, 413, 422}:
        kind = "too_long" if code == "context_length_exceeded" else "bad_request"
    elif status in RETRYABLE_STATUSES:
        kind = "unavailable"
    else:
        kind = "unavailable"
    return AIError(kind, _MESSAGES[kind], retry_after=retry_after, detail=detail)


def _retry_after_seconds(headers):
    if headers is None:
        return 0
    raw = headers.get("Retry-After") or headers.get("retry-after")
    if not raw:
        return 0
    try:
        return max(0, int(float(str(raw).strip())))
    except (TypeError, ValueError):
        return 0


def parse_json_object(content):
    """Extract one JSON object from model text, tolerating code fences."""
    if not isinstance(content, str):
        return None
    text = content.strip()
    if text.startswith("```"):
        text = re.sub(r"^```[A-Za-z0-9_-]*\s*", "", text)
        text = re.sub(r"\s*```$", "", text).strip()
    try:
        value = json.loads(text)
        return value if isinstance(value, dict) else None
    except json.JSONDecodeError:
        pass
    start = text.find("{")
    end = text.rfind("}")
    if start == -1 or end <= start:
        return None
    try:
        value = json.loads(text[start : end + 1])
    except json.JSONDecodeError:
        return None
    return value if isinstance(value, dict) else None


def _post(url, body, api_key, timeout):
    request = urllib.request.Request(
        url,
        data=body,
        headers={
            "Content-Type": "application/json",
            "Accept": "application/json",
            "Authorization": f"Bearer {api_key}",
            "User-Agent": "ArioExam/1.0",
        },
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        raw = response.read(MAX_RESPONSE_BYTES + 1)
    if len(raw) > MAX_RESPONSE_BYTES:
        raise AIError("bad_response", _MESSAGES["bad_response"], detail="response too large")
    return raw


def chat_json(system, user, *, max_tokens, temperature=0.0, timeout=None):
    """Send one JSON-mode chat completion and return the parsed object.

    Raises ``AIError`` for every failure mode. Transient failures (429/5xx,
    timeouts, network errors) are retried with exponential backoff while
    honouring the provider's ``Retry-After`` header; permanent failures
    (400/401/402/403/404) fail immediately without wasting a retry.
    """
    if not getattr(settings, "AI_ENABLED", True):
        raise AIError("disabled", _MESSAGES["disabled"])
    api_key = str(getattr(settings, "AI_API_KEY", "") or "").strip()
    base_url = str(getattr(settings, "AI_BASE_URL", "") or "").rstrip("/")
    model = str(getattr(settings, "AI_MODEL", "") or "").strip()
    if not api_key or not base_url or not model:
        raise AIError("not_configured", _MESSAGES["not_configured"])

    timeout = timeout or getattr(settings, "AI_TIMEOUT", 90)
    retries = max(0, min(5, int(getattr(settings, "AI_MAX_RETRIES", 2))))
    max_wait = max(0.0, float(getattr(settings, "AI_RETRY_MAX_WAIT", 12.0)))
    body = json.dumps(
        {
            "model": model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "response_format": {"type": "json_object"},
            "temperature": temperature,
            "max_tokens": int(max_tokens),
            "stream": False,
        },
        ensure_ascii=False,
    ).encode("utf-8")
    url = f"{base_url}/chat/completions"
    started = time.monotonic()

    for attempt in range(retries + 1):
        can_retry = attempt < retries
        try:
            raw = _post(url, body, api_key, timeout)
        except urllib.error.HTTPError as error:
            try:
                error_raw = error.read(8192)
            except OSError:
                error_raw = b""
            code, provider_message = _provider_error(error_raw)
            wait = _retry_after_seconds(error.headers)
            mapped = _error_for_status(
                error.code, code, wait, detail=f"{code}: {provider_message}"[:250]
            )
            if error.code in RETRYABLE_STATUSES and can_retry:
                delay = wait if wait > 0 else min(max_wait, 1.5 * (2**attempt))
                if delay <= max_wait:
                    _sleep(delay)
                    continue
            raise mapped from None
        except (socket.timeout, TimeoutError):
            if can_retry:
                _sleep(min(max_wait, 1.0 * (2**attempt)))
                continue
            raise AIError("timeout", _MESSAGES["timeout"]) from None
        except urllib.error.URLError as error:
            if isinstance(getattr(error, "reason", None), (socket.timeout, TimeoutError)):
                if can_retry:
                    _sleep(min(max_wait, 1.0 * (2**attempt)))
                    continue
                raise AIError("timeout", _MESSAGES["timeout"]) from None
            if can_retry:
                _sleep(min(max_wait, 1.0 * (2**attempt)))
                continue
            raise AIError("network", _MESSAGES["network"], detail=str(error.reason)[:200]) from None
        except OSError:
            if can_retry:
                _sleep(min(max_wait, 1.0 * (2**attempt)))
                continue
            raise AIError("network", _MESSAGES["network"]) from None

        try:
            envelope = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise AIError("bad_response", _MESSAGES["bad_response"], detail="invalid envelope") from None
        if not isinstance(envelope, dict):
            raise AIError("bad_response", _MESSAGES["bad_response"], detail="envelope not object")

        choices = envelope.get("choices")
        choice = choices[0] if isinstance(choices, list) and choices else None
        choice = choice if isinstance(choice, dict) else {}
        message = choice.get("message") if isinstance(choice.get("message"), dict) else {}
        content = message.get("content")
        if isinstance(content, list):
            content = "".join(
                str(part.get("text") or "")
                for part in content
                if isinstance(part, dict)
            )
        finish = str(choice.get("finish_reason") or "")
        data = parse_json_object(content)
        if data is None:
            if finish == "length":
                raise AIError("truncated", _MESSAGES["truncated"], detail="finish=length")
            raise AIError(
                "bad_response",
                _MESSAGES["bad_response"],
                detail=f"finish={finish or 'unknown'}",
            )

        usage = envelope.get("usage") if isinstance(envelope.get("usage"), dict) else {}
        details = usage.get("prompt_tokens_details")
        cached = details.get("cached_tokens") if isinstance(details, dict) else 0
        return AIResult(
            data=data,
            model=str(envelope.get("model") or model),
            prompt_tokens=_as_int(usage.get("prompt_tokens")),
            completion_tokens=_as_int(usage.get("completion_tokens")),
            total_tokens=_as_int(usage.get("total_tokens")),
            cached_tokens=_as_int(cached),
            latency_ms=int((time.monotonic() - started) * 1000),
        )

    # Unreachable in practice: the loop either returns or raises.
    raise AIError("unavailable", _MESSAGES["unavailable"])
