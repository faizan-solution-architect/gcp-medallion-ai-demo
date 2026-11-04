"""One place that creates the Gemini client and keeps us inside free-tier rate limits.

The API key comes from an AI Studio project that has NO billing account, so it is
on the free tier and cannot create a bill. Locally the key is read from .env;
on Cloud Run it is injected from Secret Manager as the GEMINI_API_KEY env var.
"""
from __future__ import annotations

import time

from google import genai
from google.genai import errors

from common.config import secret, settings

class DailyQuotaExceeded(RuntimeError):
    """The free tier's DAILY limit is used up. Retrying won't help until it resets."""


_client: genai.Client | None = None
_last_call = 0.0


def client() -> genai.Client:
    global _client
    if _client is None:
        _client = genai.Client(api_key=secret("GEMINI_API_KEY"))
    return _client


def throttle() -> None:
    """Wait so calls are at least GEMINI_MIN_SECONDS_BETWEEN_CALLS apart."""
    global _last_call
    gap = settings().gemini_min_seconds_between_calls
    wait = _last_call + gap - time.time()
    if wait > 0:
        time.sleep(wait)
    _last_call = time.time()


def with_retry(fn, *args, attempts: int = 5, **kwargs):
    """Call Gemini, backing off on 429 (rate limit) and 5xx errors."""
    delay = 10.0
    for attempt in range(1, attempts + 1):
        throttle()
        try:
            return fn(*args, **kwargs)
        except errors.APIError as exc:
            code = getattr(exc, "code", None)
            text = str(exc)
            if code == 429 and ("PerDay" in text or "per day" in text.lower()):
                raise DailyQuotaExceeded(
                    "Gemini free-tier daily limit reached; it resets within 24 hours."
                ) from exc
            if code in (429, 500, 502, 503, 504) and attempt < attempts:
                print(f"    Gemini returned {code}; waiting {delay:.0f}s (attempt {attempt}/{attempts})")
                time.sleep(delay)
                delay *= 2
                continue
            raise
