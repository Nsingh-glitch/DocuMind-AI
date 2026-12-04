import math
import re
import threading
import time
from collections import deque
from dataclasses import dataclass
from typing import Any

import httpx
import requests
from google import genai
from google.genai import errors, types
from tenacity import (
    Retrying,
    retry_if_exception,
    stop_after_attempt,
    wait_exponential,
)

from app.core.config import settings

_RATE_WINDOW_SECONDS = 60.0
_RATE_WINDOW: deque[tuple[float, int]] = deque()
_RATE_WINDOW_LOCK = threading.Lock()
_RATE_DELAY_FALLBACK_SECONDS = 62.0
_RATE_LIMIT_ATTEMPTS = 6
_SHORT_RETRY_ATTEMPTS = 3
_NETWORK_ERRORS = (
    ConnectionError,
    TimeoutError,
    httpx.TransportError,
    requests.exceptions.RequestException,
)
_RETRY_DELAY_VALUE = re.compile(
    r"^\s*(\d+(?:\.\d+)?)\s*(?:s|sec(?:ond)?s?)?\s*$",
    re.IGNORECASE,
)
_RETRY_DELAY_IN_MESSAGE = re.compile(
    r"\bretryDelay\b['\"]?\s*[:=]\s*['\"]?\s*(\d+(?:\.\d+)?)\s*(?:s|sec(?:ond)?s?)?"
    r"|\bretry\s+(?:in|after|delay(?:\s+of)?)\s+(\d+(?:\.\d+)?)\s*"
    r"(?:s|sec(?:ond)?s?)\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class EmbeddingBatch:
    vectors: list[list[float]]
    total_tokens: int
    total_characters: int


def is_transient_gemini_error(error: Exception) -> bool:
    if isinstance(error, (*_NETWORK_ERRORS, errors.ServerError)):
        return True
    if isinstance(error, errors.ClientError):
        return error.code in {408, 429}
    return False


def _retry_delay_seconds(error: errors.ClientError) -> float:
    def find_retry_delay(value: Any) -> float | None:
        if isinstance(value, dict):
            for key, item in value.items():
                if str(key).lower() == "retrydelay":
                    if isinstance(item, (int, float)) and not isinstance(item, bool):
                        return float(item)
                    if isinstance(item, str):
                        match = _RETRY_DELAY_VALUE.fullmatch(item)
                        if match:
                            return float(match.group(1))
                found = find_retry_delay(item)
                if found is not None:
                    return found
        elif isinstance(value, (list, tuple)):
            for item in value:
                found = find_retry_delay(item)
                if found is not None:
                    return found
        return None

    details = getattr(error, "details", None)
    if (delay := find_retry_delay(details)) is not None:
        return delay

    message = str(getattr(error, "message", "") or "")
    match = _RETRY_DELAY_IN_MESSAGE.search(message)
    if match:
        return float(match.group(1) or match.group(2))
    return _RATE_DELAY_FALLBACK_SECONDS


class EmbeddingClient:
    def __init__(self, client: Any | None = None) -> None:
        if client is None:
            if settings.gemini_api_key is None:
                raise RuntimeError("GEMINI_API_KEY is required to index documents")
            client = genai.Client(api_key=settings.gemini_api_key.get_secret_value())
        self.client = client

    def close(self) -> None:
        close = getattr(self.client, "close", None)
        if close is not None:
            close()

    def embed_texts(
        self,
        texts: list[str],
        task_type: str = "RETRIEVAL_DOCUMENT",
    ) -> EmbeddingBatch:
        if not texts:
            return EmbeddingBatch(vectors=[], total_tokens=0, total_characters=0)

        vectors: list[list[float]] = []
        total_tokens = 0
        total_characters = 0
        batch_size = settings.embedding_batch_size
        if settings.embedding_max_chunks_per_minute > 0:
            batch_size = min(batch_size, settings.embedding_max_chunks_per_minute)
        for offset in range(0, len(texts), batch_size):
            batch = texts[offset : offset + batch_size]
            response = self._embed_batch(batch, task_type)
            embeddings = response.embeddings or []
            if len(embeddings) != len(batch):
                raise RuntimeError("Gemini returned an unexpected number of embeddings")
            for embedding in embeddings:
                if embedding.values is None:
                    raise RuntimeError("Gemini returned an empty embedding vector")
                vector = [float(value) for value in embedding.values]
                if len(vector) != settings.embedding_dimensions:
                    raise RuntimeError("Gemini returned an embedding with an unexpected dimension")
                vectors.append(self._normalize(vector))
                if embedding.statistics is not None:
                    total_tokens += embedding.statistics.token_count or 0
            metadata = response.metadata
            total_characters += (
                metadata.billable_character_count
                if metadata is not None and metadata.billable_character_count is not None
                else sum(len(text) for text in batch)
            )
        return EmbeddingBatch(
            vectors=vectors,
            total_tokens=total_tokens,
            total_characters=total_characters,
        )

    @staticmethod
    def _normalize(vector: list[float]) -> list[float]:
        if settings.embedding_dimensions >= 3072:
            return vector
        norm = math.sqrt(sum(component * component for component in vector))
        if norm == 0:
            return vector
        return [component / norm for component in vector]

    def _embed_batch(self, texts: list[str], task_type: str):
        config = types.EmbedContentConfig(
            task_type=task_type,
            output_dimensionality=settings.embedding_dimensions,
        )
        for rate_attempt in range(_RATE_LIMIT_ATTEMPTS):
            try:
                retrying = Retrying(
                    retry=retry_if_exception(
                        lambda error: isinstance(
                            error,
                            (*_NETWORK_ERRORS, errors.ServerError),
                        )
                    ),
                    wait=wait_exponential(multiplier=1, min=1, max=8),
                    stop=stop_after_attempt(_SHORT_RETRY_ATTEMPTS),
                    reraise=True,
                )
                for attempt in retrying:
                    with attempt:
                        self._pace_outgoing_batch(len(texts))
                        return self.client.models.embed_content(
                            model=settings.embedding_model,
                            contents=texts,
                            config=config,
                        )
            except errors.ClientError as error:
                if error.code != 429 or rate_attempt == _RATE_LIMIT_ATTEMPTS - 1:
                    raise
                time.sleep(_retry_delay_seconds(error) + 2.0)
        raise RuntimeError("Gemini embedding request did not return a response")

    @staticmethod
    def _pace_outgoing_batch(chunk_count: int) -> None:
        limit = settings.embedding_max_chunks_per_minute
        if limit == 0:
            return

        while True:
            with _RATE_WINDOW_LOCK:
                now = time.monotonic()
                while _RATE_WINDOW and now - _RATE_WINDOW[0][0] >= _RATE_WINDOW_SECONDS:
                    _RATE_WINDOW.popleft()
                window_chunks = sum(count for _, count in _RATE_WINDOW)
                if window_chunks + chunk_count <= limit:
                    _RATE_WINDOW.append((now, chunk_count))
                    return
                wait_seconds = _RATE_WINDOW_SECONDS - (now - _RATE_WINDOW[0][0])
            time.sleep(max(wait_seconds, 0.0))
