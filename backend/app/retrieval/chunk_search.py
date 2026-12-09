import re

from sqlalchemy import select, func

from app.database.connection import SessionLocal
from app.database.models import Document, DocumentChunk
from app.security.context import AuthContext
from app.security.policies import document_access_clause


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

    def semantic_search(self, query: str, context: AuthContext, k: int = 10):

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
                == self.embedding_service.model_name,
                Document.processing_status.in_(("ready", "needs_review")),
                document_access_clause(context),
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

    def keyword_search(self, query: str, context: AuthContext, k: int = 10):
        terms = [
            term
            for term in re.findall(r"[A-Za-z0-9]+", query)
            if len(term) > 1
        ]
        if not terms:
            return []

        search_vector = func.to_tsvector(
            "english",
            Document.title + " " + DocumentChunk.content
        )

        # A natural-language question passed to plainto_tsquery becomes a
        # conjunction of every term. One absent word (for example "four")
        # can therefore suppress every otherwise relevant payment chunk.
        # websearch_to_tsquery safely parses this explicit OR expression and
        # leaves precision to rank fusion and the cross-encoder reranker.
        search_query = func.websearch_to_tsquery(
            "english",
            " OR ".join(terms)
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
                == self.embedding_service.model_name,
                Document.processing_status.in_(("ready", "needs_review")),
                document_access_clause(context),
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
