from sqlalchemy import select, func

from app.database.connection import SessionLocal
from app.database.models import Document, DocumentChunk


class ChunkSearchEngine:

    def __init__(self, embedding_service):

        self.embedding_service = embedding_service

    def format_result(self, chunk, document, score):

        return {
            "id": chunk.id,
            "document_id": document.id,
            "title": document.title,
            "category": document.category,
            "chunk_index": chunk.chunk_index,
            "content": chunk.content,
            "score": float(score)
        }

    def semantic_search(self, query: str, k: int = 10):

        embedding = self.embedding_service.embed(
            query
        ).tolist()

        distance = DocumentChunk.embedding.cosine_distance(
            embedding
        )

        statement = (
            select(DocumentChunk, Document, distance)
            .join(
                Document,
                Document.id == DocumentChunk.document_id
            )
            .where(
                DocumentChunk.embedding_model
                == self.embedding_service.model_name
            )
            .order_by(distance)
            .limit(k)
        )

        with SessionLocal() as session:

            rows = session.execute(statement).all()

            return [
                self.format_result(
                    chunk, document, 1 - distance
                )
                for chunk, document, distance in rows
            ]

    def keyword_search(self, query: str, k: int = 10):
        search_vector = func.to_tsvector(
            "english",
            Document.title + " " + DocumentChunk.content
        )

        search_query = func.plainto_tsquery(
            "english",
            query
        )

        rank = func.ts_rank_cd(
            search_vector,
            search_query
        )

        statement = (
            select(DocumentChunk, Document, rank)
            .join(
                Document,
                Document.id == DocumentChunk.document_id
            )
            .where(
                search_vector.op("@@")(search_query),
                DocumentChunk.embedding_model
                == self.embedding_service.model_name
            )
            .order_by(rank.desc(), DocumentChunk.id)
            .limit(k)
        )

        with SessionLocal() as session:
            rows = session.execute(statement).all()

            return [
                self.format_result(
                    chunk, document, score
                )
                for chunk, document, score in rows
            ]