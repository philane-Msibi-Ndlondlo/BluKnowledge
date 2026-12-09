from sqlalchemy import select

from app.database.connection import SessionLocal
from app.database.models import Document
from app.security.context import AuthContext
from app.security.policies import document_access_clause


class VectorSearchEngine:

    def __init__(self, embedding_service):

        self.embedding_service = embedding_service

    def search(
            self,
            query: str,
            context: AuthContext,
            k: int = 3,
            category: str | None = None
    ):

        if not query.strip():
            raise ValueError("Query cannot be empty")

        if k < 1:
            raise ValueError("K must be greater than zero")

        query_embedding = (
            self.embedding_service.embed(query).tolist()
        )

        distance = Document.embedding.cosine_distance(
            query_embedding
        )

        statement = (
            select(
                Document,
                distance.label("distance")
            )
            .where(
                Document.embedding_model
                == self.embedding_service.model_name,
                Document.processing_status.in_(("ready", "needs_review")),
                document_access_clause(context),
            )
            .order_by(distance)
            .limit(k)
        )

        if category is not None:
            statement = statement.where(
                Document.category == category
            )

        with SessionLocal() as session:

            rows = session.execute(statement).all()

            return [
                {
                    "id": document.id,
                    "title": document.title,
                    "category": document.category,
                    "content": document.content,
                    "score": float(1 - distance)
                }
                for document, distance in rows
            ]
