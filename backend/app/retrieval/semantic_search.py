import json
import numpy as np

from pathlib import Path

from app.retrieval.similarity import cosine_similarity
from app.embeddings.local_embeddings import (
    LocalEmbeddingService
)


class SemanticSearchEngine:

    def __init__(self, embedding_service: LocalEmbeddingService, documents_path: Path):

        self.embedding_service = embedding_service
        self.documents_path = documents_path

        self.documents = self.load_documents()

    def load_documents(self):

        with self.documents_path.open(encoding="utf-8") as file:
            data = json.load(file)

        return data["documents"]

    def search(self, query: str, k: int = 3) -> list[dict]:

        query_embedding = self.embedding_service.embed(query)

        results = []

        for document in self.documents:
            doc_np = np.array(document['embedding'])

            score = cosine_similarity(query_embedding, doc_np)

            results.append({"id": document["id"], "title" : document['title'], "category": document["category"],"content" : document['content'], "score": score})

        results = sorted(results, key=lambda x: x["score"], reverse=True)
        return results[:k]


