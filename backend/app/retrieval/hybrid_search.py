from app.retrieval.rank_fusion import (
    reciprocal_rank_fusion
)


class HybridSearchEngine:

    def __init__(self, chunk_search, reranker):

        self.chunk_search = chunk_search
        self.reranker = reranker

    def search(self, query: str, k: int = 3):

        if not query.strip():
            raise ValueError("Query cannot be empty")

        if not 1 <= k <= 50:
            raise ValueError("Invalid K value")

        candidate_count = max(10, k * 2)

        semantic_results = (
            self.chunk_search.semantic_search(
                query, k=candidate_count
            )
        )

        keyword_results = (
            self.chunk_search.keyword_search(
                query, k=candidate_count
            )
        )

        combined = reciprocal_rank_fusion([
            semantic_results,
            keyword_results
        ])

        return self.reranker.rerank(
            query,
            combined[:candidate_count],
            k=k
        )