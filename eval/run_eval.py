import argparse
import asyncio
import json
import math
import sys
import time
from pathlib import Path
from statistics import mean
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "backend"))

from app.db.session import AsyncSessionLocal
from app.services.embeddings import EmbeddingBatch, EmbeddingClient
from app.services.retrieval import RetrievalMode, retrieve_chunks

MODES: tuple[RetrievalMode, ...] = ("semantic", "keyword", "hybrid")


def embed_query(question: str) -> EmbeddingBatch:
    client = EmbeddingClient()
    try:
        return client.embed_texts([question], task_type="RETRIEVAL_QUERY")
    finally:
        client.close()


def load_dataset(path: Path) -> list[dict[str, Any]]:
    entries = []
    with path.open(encoding="utf-8") as dataset_file:
        for line_number, line in enumerate(dataset_file, start=1):
            if line.strip():
                entry = json.loads(line)
                required = {
                    "question",
                    "expected_answer",
                    "expected_document",
                    "expected_page",
                }
                missing = required - entry.keys()
                if missing:
                    raise ValueError(f"{path}:{line_number}: missing fields {sorted(missing)}")
                entries.append(entry)
    if not entries:
        raise ValueError(f"Evaluation dataset is empty: {path}")
    return entries


def is_relevant(result, entry: dict[str, Any]) -> bool:
    return (
        result.filename.casefold() == entry["expected_document"].casefold()
        and result.page_number == entry["expected_page"]
    )


def calculate_metrics(
    results: list[list[Any]],
    entries: list[dict[str, Any]],
    k: int,
    latencies: list[float],
) -> dict[str, float]:
    recalls = []
    precisions = []
    reciprocal_ranks = []
    ndcgs = []
    for query_results, entry in zip(results, entries, strict=True):
        top_results = query_results[:k]
        relevant_ranks = [
            rank
            for rank, result in enumerate(top_results, start=1)
            if is_relevant(result, entry)
        ]
        hit_count = len(relevant_ranks)
        recalls.append(float(hit_count > 0))
        precisions.append(hit_count / k)
        reciprocal_ranks.append(1.0 / relevant_ranks[0] if relevant_ranks else 0.0)
        dcg = sum(1.0 / math.log2(rank + 1) for rank in relevant_ranks)
        ideal_dcg = 1.0
        ndcgs.append(dcg / ideal_dcg)
    return {
        f"recall@{k}": mean(recalls),
        f"precision@{k}": mean(precisions),
        "mrr": mean(reciprocal_ranks),
        f"ndcg@{k}": mean(ndcgs),
        "average_retrieval_latency_ms": mean(latencies) * 1000,
    }


async def evaluate(
    entries: list[dict[str, Any]],
    organization_id: str,
    knowledge_base_id: str,
    k: int,
) -> dict[str, dict[str, float]]:
    from uuid import UUID

    organization_uuid = UUID(organization_id)
    knowledge_base_uuid = UUID(knowledge_base_id)
    result_by_mode: dict[str, list[list[Any]]] = {mode: [] for mode in MODES}
    latency_by_mode: dict[str, list[float]] = {mode: [] for mode in MODES}

    async with AsyncSessionLocal() as session:
        for entry in entries:
            embedding = await asyncio.to_thread(embed_query, entry["question"])
            for mode in MODES:
                start = time.perf_counter()
                retrieved = await retrieve_chunks(
                    session=session,
                    organization_id=organization_uuid,
                    knowledge_base_id=knowledge_base_uuid,
                    query=entry["question"],
                    query_embedding=embedding.vectors[0],
                    mode=mode,
                    limit=k,
                    min_score=0,
                )
                latency_by_mode[mode].append(time.perf_counter() - start)
                result_by_mode[mode].append(retrieved)

    return {
        mode: calculate_metrics(
            result_by_mode[mode],
            entries,
            k,
            latency_by_mode[mode],
        )
        for mode in MODES
    }


def format_markdown(results: dict[str, dict[str, float]]) -> str:
    headers = [
        "Mode",
        *next(iter(results.values())).keys(),
    ]
    rows = ["| " + " | ".join(headers) + " |", "| " + " | ".join("---" for _ in headers) + " |"]
    for mode, metrics in results.items():
        rows.append(
            "| "
            + " | ".join(
                [mode, *(f"{value:.4f}" for value in metrics.values())]
            )
            + " |"
        )
    return "\n".join(rows)


def main() -> None:
    parser = argparse.ArgumentParser(description="Compare DocuMind retrieval strategies.")
    parser.add_argument(
        "--dataset",
        type=Path,
        default=Path(__file__).with_name("dataset.sample.jsonl"),
    )
    parser.add_argument("--organization-id", required=True)
    parser.add_argument("--knowledge-base-id", required=True)
    parser.add_argument("-k", type=int, default=5)
    parser.add_argument("--format", choices=("json", "markdown"), default="json")
    args = parser.parse_args()
    if args.k < 1:
        parser.error("-k must be positive")

    results = asyncio.run(
        evaluate(
            load_dataset(args.dataset),
            args.organization_id,
            args.knowledge_base_id,
            args.k,
        )
    )
    if args.format == "markdown":
        print(format_markdown(results))
    else:
        print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
