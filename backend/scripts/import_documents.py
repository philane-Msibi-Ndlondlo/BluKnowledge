import json

from pathlib import Path

from app.database.connection import SessionLocal
from app.database.models import Document


path = (
    Path(__file__).resolve().parents[1]
    / "data"
    / "local_embedded_documents.json"
)

with path.open(encoding="utf-8") as file:
    data = json.load(file)

if data["dimensions"] != 384:
    raise ValueError("Incompatible embedding dimensions")

if data["embedding_model"] != (
    "sentence-transformers/all-MiniLM-L6-v2"
):
    raise ValueError("Incompatible embedding model")

with SessionLocal.begin() as session:

    for item in data["documents"]:

        document = Document(
            id=item["id"],
            title=item["title"],
            category=item["category"],
            content=item["content"],
            embedding_model=data["embedding_model"],
            embedding=item["embedding"]
        )

        session.merge(document)

        print(f"Imported: {document.title}")