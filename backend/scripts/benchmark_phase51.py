from __future__ import annotations

import json
import os
import platform
import resource
import statistics
from time import perf_counter, process_time

from sqlalchemy import func, select, text

from app.database.connection import SessionLocal
from app.database.models import Document, DocumentChunk, ProcessingJob
from app.embeddings.local_embeddings import LocalEmbeddingService
from app.rag.rag_service import RAGService
from app.retrieval.chunk_search import ChunkSearchEngine
from app.retrieval.hybrid_search import HybridSearchEngine
from app.retrieval.reranker import DocumentReranker
from app.security.context import AppRole, AuthContext


def summary(values: list[float]) -> dict:
    ordered = sorted(values)

    def percentile(fraction: float) -> float:
        position = (len(ordered) - 1) * fraction
        lower = int(position)
        upper = min(lower + 1, len(ordered) - 1)
        return ordered[lower] + (ordered[upper] - ordered[lower]) * (position - lower)

    return {
        "samples": len(values),
        "mean_ms": round(statistics.fmean(values), 3),
        "median_ms": round(statistics.median(values), 3),
        "p95_ms": round(percentile(0.95), 3),
        "p99_ms": round(percentile(0.99), 3),
    }


def main() -> None:
    organization_id = os.getenv("BENCHMARK_ORGANIZATION_ID") or os.getenv("CLERK_ALLOWED_ORGANIZATION_ID")
    if not organization_id:
        raise SystemExit("BENCHMARK_ORGANIZATION_ID is required")
    sample_count = max(5, min(int(os.getenv("BENCHMARK_SAMPLES", "20")), 200))
    context = AuthContext(
        user_id=os.getenv("BENCHMARK_USER_ID", "phase51-benchmark"),
        organization_id=organization_id,
        role=AppRole.ADMINISTRATOR,
    )
    queries = [
        "client service agreement value",
        "deposit amount and payment milestones",
        "agreement obligations and delivery dates",
        "invoice amount and payment date",
    ]

    with SessionLocal() as session:
        document_count = session.scalar(
            select(func.count(Document.id)).where(Document.organization_id == organization_id)
        ) or 0
        chunk_count = session.scalar(
            select(func.count(DocumentChunk.id)).join(Document).where(Document.organization_id == organization_id)
        ) or 0
        processing_durations = list(session.scalars(
            select(ProcessingJob.processing_duration_ms).where(
                ProcessingJob.organization_id == organization_id,
                ProcessingJob.processing_duration_ms.is_not(None),
            )
        ))

    embedding = LocalEmbeddingService()
    chunks = ChunkSearchEngine(embedding)
    hybrid = HybridSearchEngine(chunks, DocumentReranker())
    rag = object.__new__(RAGService)

    # Warm model and database caches before recording samples.
    hybrid.search_with_diagnostics(queries[0], context=context, k=5)
    database_ms: list[float] = []
    semantic_ms: list[float] = []
    hybrid_ms: list[float] = []
    rerank_ms: list[float] = []
    context_ms: list[float] = []
    cpu_started = process_time()
    for index in range(sample_count):
        query = queries[index % len(queries)]
        started = perf_counter()
        with SessionLocal() as session:
            session.execute(text("SELECT 1")).scalar_one()
        database_ms.append((perf_counter() - started) * 1000)

        started = perf_counter()
        chunks.semantic_search(query, context=context, k=20)
        semantic_ms.append((perf_counter() - started) * 1000)

        started = perf_counter()
        results, diagnostics = hybrid.search_with_diagnostics(query, context=context, k=5)
        hybrid_ms.append((perf_counter() - started) * 1000)
        rerank_ms.append(float(diagnostics["latency_seconds"]["reranking"]) * 1000)

        started = perf_counter()
        RAGService.select_context_with_diagnostics(rag, results)
        context_ms.append((perf_counter() - started) * 1000)

    maximum_resident = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    if platform.system() != "Darwin":
        maximum_resident *= 1024
    print(json.dumps({
        "methodology": "warmed local models; synchronous read-only samples; no external inference",
        "hardware": {"platform": platform.platform(), "logical_cpus": os.cpu_count()},
        "dataset": {"documents": document_count, "chunks": chunk_count},
        "sample_count": sample_count,
        "latency": {
            "database_ping": summary(database_ms),
            "semantic_search": summary(semantic_ms),
            "hybrid_retrieval": summary(hybrid_ms),
            "reranking_within_hybrid": summary(rerank_ms),
            "context_selection": summary(context_ms),
        },
        "processing_duration_ms": summary([float(value) for value in processing_durations]) if processing_durations else None,
        "process_cpu_seconds": round(process_time() - cpu_started, 3),
        "maximum_resident_memory_bytes": maximum_resident,
        "limitations": [
            "Small development corpus",
            "Single process and no network load balancer",
            "Provider inference excluded",
            "Results are not a production capacity claim",
        ],
    }, indent=2))


if __name__ == "__main__":
    main()
