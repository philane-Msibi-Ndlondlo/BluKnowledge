from sentence_transformers import CrossEncoder


class DocumentReranker:

    def __init__(self):

        self.model = CrossEncoder(
            "cross-encoder/ms-marco-MiniLM-L6-v2"
        )

    def rerank(
        self,
        query: str,
        documents: list[dict],
        k: int = 3
    ):

        if not documents:
            return []

        pairs = [
            (
                query,
                f"{doc['title']}\n{doc['content']}"
            )
            for doc in documents
        ]

        scores = self.model.predict(pairs)

        results = [
            {
                **document,
                "retrieval_score": document["score"],
                "rerank_score": float(score),
                "score": float(score)
            }
            for document, score in zip(
                documents, scores, strict=True
            )
        ]

        results.sort(
            key=lambda item: item["rerank_score"],
            reverse=True
        )

        return results[:k]