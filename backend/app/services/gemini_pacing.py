import asyncio
import threading
import time
from collections.abc import Awaitable, Callable
from typing import TypeVar

from google.genai import errors

from app.services.embeddings import _retry_delay_seconds

T = TypeVar("T")

_REQUEST_INTERVAL_SECONDS = 1.0
_RATE_LIMIT_ATTEMPTS = 4
_SCHEDULE_LOCK = threading.Lock()
_NEXT_REQUEST_AT = 0.0


async def pace_gemini_request() -> None:
    global _NEXT_REQUEST_AT
    with _SCHEDULE_LOCK:
        now = time.monotonic()
        scheduled_at = max(now, _NEXT_REQUEST_AT)
        _NEXT_REQUEST_AT = scheduled_at + _REQUEST_INTERVAL_SECONDS
        delay = scheduled_at - now
    if delay > 0:
        await asyncio.sleep(delay)


async def run_gemini_request(request: Callable[[], Awaitable[T]]) -> T:
    for attempt in range(_RATE_LIMIT_ATTEMPTS):
        await pace_gemini_request()
        try:
            return await request()
        except errors.ClientError as error:
            if error.code != 429 or attempt == _RATE_LIMIT_ATTEMPTS - 1:
                raise
            await asyncio.sleep(_retry_delay_seconds(error) + 2.0)
    raise RuntimeError("Gemini request did not return a response")
