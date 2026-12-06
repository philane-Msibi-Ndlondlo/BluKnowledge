import json

from pathlib import Path

from app.embeddings.local_embeddings import (
    LocalEmbeddingService
)


def index_documents():

    data_path = Path(__file__).resolve().parents[1] / "data"

    input_path = data_path / "documents.json"
    output_path = data_path / "local_embedded_documents.json"

    service = LocalEmbeddingService()

    with input_path.open(encoding="utf-8") as file:
        documents = json.load(file)

    if not documents:
        raise ValueError("No documents to index")

    texts = [
        f"{document['title']}\n{document['content']}"
        for document in documents
    ]

    embeddings = service.embed_batch(texts)

    for document, embedding in zip(
        documents, embeddings, strict=True
    ):
        document["embedding"] = embedding.tolist()

        print(f"Indexed: {document['title']}")

    with output_path.open("w", encoding="utf-8") as file:

        json.dump(
            {
                "embedding_model": service.model_name,
                "dimensions": len(embeddings[0]),
                "documents": documents
            },
            file,
            indent=2
        )

    print(f"Successfully indexed {len(documents)} documents")
    print(f"Saved to: {output_path}")


if __name__ == "__main__":
    index_documents()