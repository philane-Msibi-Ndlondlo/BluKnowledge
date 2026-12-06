import json

from pathlib import Path
from statistics import mean

from app.embeddings.local_embeddings import (
    LocalEmbeddingService
)

from app.retrieval.vector_search import (
    VectorSearchEngine
)

from app.evaluation.retrieval_metrics import (
    precision_at_k,
    recall_at_k,
    reciprocal_rank
)


service = LocalEmbeddingService()
engine = VectorSearchEngine(service)

path = (
    Path(__file__).resolve().parents[1]
    / "data"
    / "retrieval_evaluation.json"
)

with path.open(encoding="utf-8") as file:
    dataset = json.load(file)

precisions = []
recalls = []
reciprocal_ranks = []
hits = []

k = 3

for case in dataset:

    results = engine.search(case["query"], k=k)

    retrieved_ids = [
        result["id"] for result in results
    ]

    expected_ids = case["expected_ids"]

    precision = precision_at_k(
        expected_ids, retrieved_ids, k
    )

    recall = recall_at_k(
        expected_ids, retrieved_ids, k
    )

    rr = reciprocal_rank(
        expected_ids, retrieved_ids
    )

    precisions.append(precision)
    recalls.append(recall)
    reciprocal_ranks.append(rr)
    hits.append(int(rr > 0))

    print(case["query"])
    print("Expected:", expected_ids)
    print("Retrieved:", retrieved_ids)
    print("Reciprocal rank:", rr)
    print("---------------------")


print("Precision@3:", mean(precisions))
print("Recall@3:", mean(recalls))
print("Hit Rate@3:", mean(hits))
print("MRR@3:", mean(reciprocal_ranks))