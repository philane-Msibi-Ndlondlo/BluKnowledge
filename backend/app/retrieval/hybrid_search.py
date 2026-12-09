import hashlib
from time import perf_counter

from app.retrieval.rank_fusion import (
    reciprocal_rank_fusion
)
from app.security.context import AuthContext


class HybridSearchEngine:

    def __init__(self, chunk_search, reranker):

        self.chunk_search = chunk_search
        self.reranker = reranker

    def search(self, query: str, context: AuthContext, k: int = 3):

        results, _ = self.search_with_diagnostics(query, context=context, k=k)
        return results

    def search_with_diagnostics(self, query: str, context: AuthContext, k: int = 3):

        if not query.strip():
            raise ValueError("Query cannot be empty")

        if not 1 <= k <= 50:
            raise ValueError("Invalid K value")

        # Retrieve enough candidates to survive duplicate-content collapse.
        # The development corpus can contain multiple records for the same
        # synthetic source, and treating their identical chunks as distinct
        # can crowd unique supporting evidence out of a small Top-K context.
        candidate_count = max(20, k * 4)

        semantic_started = perf_counter()
        semantic_results = (
            self.chunk_search.semantic_search(
                query, context=context, k=candidate_count
            )
        )
        semantic_latency = perf_counter() - semantic_started

        keyword_started = perf_counter()
        keyword_results = (
            self.chunk_search.keyword_search(
                query, context=context, k=candidate_count
            )
        )
        keyword_latency = perf_counter() - keyword_started

        fusion_started = perf_counter()
        combined = reciprocal_rank_fusion([
            semantic_results,
            keyword_results
        ])
        fusion_latency = perf_counter() - fusion_started

        deduplicated = []
        fingerprints = {}
        duplicate_candidates = []
        for candidate in combined:
            normalised_content = " ".join(candidate["content"].split())
            fingerprint = hashlib.sha256(normalised_content.encode("utf-8")).hexdigest()
            duplicate_of = fingerprints.get(fingerprint)
            if duplicate_of is not None:
                duplicate_candidates.append({
                    "id": candidate["id"],
                    "duplicate_of": duplicate_of,
                })
                continue
            fingerprints[fingerprint] = candidate["id"]
            deduplicated.append(candidate)

        rerank_started = perf_counter()
        ranked_candidates = self.reranker.rerank(
            query,
            deduplicated[:candidate_count],
            k=candidate_count
        )
        rerank_latency = perf_counter() - rerank_started

        primary = ranked_candidates[:k]
        primary_keys = {
            (item["document_id"], item["chunk_index"])
            for item in primary
        }
        neighbour_candidates = [
            item
            for item in ranked_candidates[k:]
            if any(
                item["document_id"] == selected["document_id"]
                and abs(item["chunk_index"] - selected["chunk_index"]) == 1
                for selected in primary
            )
            and (item["document_id"], item["chunk_index"]) not in primary_keys
        ]
        neighbour_limit = min(2, max(1, k // 2))
        expanded_neighbours = neighbour_candidates[:neighbour_limit]
        reranked = primary + expanded_neighbours

        diagnostics = {
            "semantic_candidates": [
                {"id": item["id"], "rank": rank}
                for rank, item in enumerate(semantic_results, start=1)
            ],
            "keyword_candidates": [
                {"id": item["id"], "rank": rank}
                for rank, item in enumerate(keyword_results, start=1)
            ],
            "fused_candidates": [
                {"id": item["id"], "rank": rank, "score": item["score"]}
                for rank, item in enumerate(combined[:candidate_count], start=1)
            ],
            "duplicate_candidates": duplicate_candidates,
            "deduplicated_candidate_count": len(deduplicated),
            "reranked_candidates": [
                {
                    "id": item["id"],
                    "rank": rank,
                    "retrieval_score": item["retrieval_score"],
                    "rerank_score": item["rerank_score"],
                }
                for rank, item in enumerate(reranked, start=1)
            ],
            "primary_candidate_ids": [item["id"] for item in primary],
            "expanded_neighbour_ids": [item["id"] for item in expanded_neighbours],
            "latency_seconds": {
                "semantic": round(semantic_latency, 6),
                "keyword": round(keyword_latency, 6),
                "fusion": round(fusion_latency, 6),
                "reranking": round(rerank_latency, 6),
            },
        }
        return reranked, diagnostics
