from types import SimpleNamespace

from app.core.config import settings
from app.services.embeddings import EmbeddingClient


class FakeEmbeddingEndpoint:
    def __init__(self):
        self.calls = []

    def embed_content(self, **kwargs):
        self.calls.append(kwargs)
        texts = kwargs["contents"]
        return SimpleNamespace(
            embeddings=[
                SimpleNamespace(
                    values=[float(index + 1), 0.0, 1.0],
                    statistics=SimpleNamespace(token_count=7),
                )
                for index in range(len(texts))
            ],
            metadata=SimpleNamespace(billable_character_count=sum(map(len, texts))),
        )


def test_embeddings_are_batched_ordered_and_usage_is_accumulated(monkeypatch):
    endpoint = FakeEmbeddingEndpoint()
    monkeypatch.setattr(settings, "embedding_batch_size", 2)
    monkeypatch.setattr(settings, "embedding_dimensions", 3)
    monkeypatch.setattr(settings, "embedding_model", "test-model")

    result = EmbeddingClient(
        client=SimpleNamespace(models=endpoint)
    ).embed_texts(["first", "second", "third"])

    assert [len(call["contents"]) for call in endpoint.calls] == [2, 1]
    assert len(result.vectors) == 3
    assert all(abs(sum(value * value for value in vector) - 1.0) < 1e-9 for vector in result.vectors)
    assert result.total_tokens == 21
    assert result.total_characters == len("firstsecondthird")
    assert all(call["model"] == "test-model" for call in endpoint.calls)
    assert all(call["config"].task_type == "RETRIEVAL_DOCUMENT" for call in endpoint.calls)


def test_embeddings_empty_input_does_not_call_provider():
    endpoint = FakeEmbeddingEndpoint()

    result = EmbeddingClient(
        client=SimpleNamespace(models=endpoint)
    ).embed_texts([])

    assert result.vectors == []
    assert result.total_tokens == 0
    assert endpoint.calls == []
