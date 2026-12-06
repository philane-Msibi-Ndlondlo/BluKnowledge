from pathlib import Path

from app.embeddings.local_embeddings import (
    LocalEmbeddingService
)

from app.retrieval.semantic_search import (
    SemanticSearchEngine
)


service = LocalEmbeddingService()

search_engine = SemanticSearchEngine(
    embedding_service=service,
    documents_path=(
        Path(__file__).parent
        / "data"
        / "local_embedded_documents.json"
    )
)

while True:

    query = input("Search BluKnowledge: ")

    if query.lower() == "exit":
        break

    results = search_engine.search(query, k=3)

    for result in results:

        print("--------------------")
        print("Title:", result["title"])
        print("Score:", result["score"])
        print("Content:", result["content"])