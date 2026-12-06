from app.embeddings.local_embeddings import (
    LocalEmbeddingService
)

from app.retrieval.vector_search import (
    VectorSearchEngine
)

service = LocalEmbeddingService()

search_engine = VectorSearchEngine(service)

while True:

    query = input("\nSearch BluKnowledge: ")

    if query.lower() == "exit":
        break

    results = search_engine.search(
        query="What are our payment requirements?",
        k=3,
        category="finance"
    )

    for result in results:
        print("-----------------------")
        print("Title:", result["title"])
        print("Score:", round(result["score"], 4))
        print("Content:", result["content"])