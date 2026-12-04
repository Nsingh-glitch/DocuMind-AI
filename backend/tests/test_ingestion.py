import math
from types import SimpleNamespace

from google.genai import errors

from app.services import embeddings as embeddings_service
from app.core.config import settings
from app.services.embeddings import EmbeddingClient


class GeminiEmbeddingMock:
    def __init__(self):
        self.calls = []

    def embed_content(self, **kwargs):
        self.calls.append(kwargs)
        texts = kwargs["contents"]
        return SimpleNamespace(
            embeddings=[
                SimpleNamespace(
                    values=[3.0, 4.0, 0.0],
                    statistics=SimpleNamespace(token_count=5),
                )
                for _ in texts
            ],
            metadata=SimpleNamespace(billable_character_count=sum(map(len, texts))),
        )


def test_gemini_embedding_uses_query_task_and_normalizes_vectors(monkeypatch):
    endpoint = GeminiEmbeddingMock()
    monkeypatch.setattr(settings, "embedding_batch_size", 10)
    monkeypatch.setattr(settings, "embedding_dimensions", 3)
    monkeypatch.setattr(settings, "embedding_model", "gemini-embedding-001")
    client = SimpleNamespace(models=endpoint)

    result = EmbeddingClient(client=client).embed_texts(
        ["reimbursement query"],
        task_type="RETRIEVAL_QUERY",
    )

    assert endpoint.calls[0]["model"] == "gemini-embedding-001"
    assert endpoint.calls[0]["contents"] == ["reimbursement query"]
    assert endpoint.calls[0]["config"].task_type == "RETRIEVAL_QUERY"
    assert endpoint.calls[0]["config"].output_dimensionality == 3
    assert result.vectors == [[0.6, 0.8, 0.0]]
    assert math.isclose(sum(component**2 for component in result.vectors[0]), 1.0)
    assert result.total_tokens == 5
    assert result.total_characters == len("reimbursement query")


def test_gemini_embedding_default_task_is_retrieval_document(monkeypatch):
    endpoint = GeminiEmbeddingMock()
    monkeypatch.setattr(settings, "embedding_dimensions", 3)

    EmbeddingClient(client=SimpleNamespace(models=endpoint)).embed_texts(["source text"])

    assert endpoint.calls[0]["config"].task_type == "RETRIEVAL_DOCUMENT"


def test_retry_delay_is_extracted_from_details_and_message():
    detailed_error = errors.ClientError(
        429,
        {
            "error": {
                "status": "RESOURCE_EXHAUSTED",
                "details": [
                    {
                        "@type": "type.googleapis.com/google.rpc.RetryInfo",
                        "retryDelay": "4.5s",
                    }
                ],
            }
        },
    )
    message_error = errors.ClientError(
        429,
        {"error": {"message": "Quota exceeded; retry after 9 seconds"}},
    )
    fallback_error = errors.ClientError(
        429,
        {"error": {"message": "Quota exceeded"}},
    )

    assert embeddings_service._retry_delay_seconds(detailed_error) == 4.5
    assert embeddings_service._retry_delay_seconds(message_error) == 9
    assert embeddings_service._retry_delay_seconds(fallback_error) == 62


def test_rate_limited_batch_resumes_without_reembedding_prior_batches(monkeypatch):
    class RateLimitedEndpoint:
        def __init__(self):
            self.calls = []
            self.rate_limit_raised = False

        def embed_content(self, **kwargs):
            contents = kwargs["contents"]
            self.calls.append(contents)
            if contents == ["last"] and not self.rate_limit_raised:
                self.rate_limit_raised = True
                raise errors.ClientError(
                    429,
                    {
                        "error": {
                            "status": "RESOURCE_EXHAUSTED",
                            "details": [{"retryDelay": "5s"}],
                        }
                    },
                )
            return SimpleNamespace(
                embeddings=[
                    SimpleNamespace(
                        values=[3.0, 4.0, 0.0],
                        statistics=SimpleNamespace(token_count=2),
                    )
                    for _ in contents
                ],
                metadata=SimpleNamespace(billable_character_count=sum(map(len, contents))),
            )

    endpoint = RateLimitedEndpoint()
    sleeps = []
    monkeypatch.setattr(settings, "embedding_batch_size", 2)
    monkeypatch.setattr(settings, "embedding_max_chunks_per_minute", 0)
    monkeypatch.setattr(settings, "embedding_dimensions", 3)
    monkeypatch.setattr(settings, "embedding_model", "gemini-embedding-001")
    monkeypatch.setattr(embeddings_service.time, "sleep", sleeps.append)

    result = EmbeddingClient(client=SimpleNamespace(models=endpoint)).embed_texts(
        ["first", "second", "last"]
    )

    assert endpoint.calls == [["first", "second"], ["last"], ["last"]]
    assert sleeps == [7]
    assert len(result.vectors) == 3
    assert result.total_tokens == 6
    assert result.total_characters == len("firstsecondlast")


def test_rate_limit_attempts_stop_after_six_calls(monkeypatch):
    class AlwaysLimitedEndpoint:
        def __init__(self):
            self.calls = 0

        def embed_content(self, **_kwargs):
            self.calls += 1
            raise errors.ClientError(
                429,
                {"error": {"details": [{"retryDelay": "3s"}]}},
            )

    endpoint = AlwaysLimitedEndpoint()
    sleeps = []
    monkeypatch.setattr(settings, "embedding_max_chunks_per_minute", 0)
    monkeypatch.setattr(settings, "embedding_dimensions", 3)
    monkeypatch.setattr(embeddings_service.time, "sleep", sleeps.append)

    try:
        EmbeddingClient(client=SimpleNamespace(models=endpoint)).embed_texts(["source"])
    except errors.ClientError as error:
        assert error.code == 429
    else:
        raise AssertionError("exhausted rate-limit attempts should raise the final 429")

    assert endpoint.calls == 6
    assert sleeps == [5] * 5


def test_embedding_chunk_pacing_uses_a_sliding_minute_window(monkeypatch):
    class SimpleEndpoint:
        def __init__(self):
            self.calls = []

        def embed_content(self, **kwargs):
            self.calls.append(kwargs["contents"])
            return SimpleNamespace(
                embeddings=[
                    SimpleNamespace(values=[3.0, 4.0, 0.0], statistics=None)
                    for _ in kwargs["contents"]
                ],
                metadata=SimpleNamespace(billable_character_count=0),
            )

    endpoint = SimpleEndpoint()
    clock = [0.0]
    sleeps = []
    embeddings_service._RATE_WINDOW.clear()
    monkeypatch.setattr(settings, "embedding_batch_size", 1)
    monkeypatch.setattr(settings, "embedding_max_chunks_per_minute", 2)
    monkeypatch.setattr(settings, "embedding_dimensions", 3)
    monkeypatch.setattr(embeddings_service.time, "monotonic", lambda: clock[0])

    def sleep(seconds):
        sleeps.append(seconds)
        clock[0] += seconds

    monkeypatch.setattr(embeddings_service.time, "sleep", sleep)

    EmbeddingClient(client=SimpleNamespace(models=endpoint)).embed_texts(
        ["one", "two", "three"]
    )

    assert endpoint.calls == [["one"], ["two"], ["three"]]
    assert sleeps == [60]
