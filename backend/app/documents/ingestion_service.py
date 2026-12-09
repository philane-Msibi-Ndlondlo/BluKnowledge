from pathlib import Path
from uuid import uuid4

import numpy as np

from app.database.connection import SessionLocal
from app.database.models import (
    Document,
    DocumentChunk,
    DocumentIntelligence
)

from app.documents.extractor import DocumentExtractor
from app.documents.docling_extractor import DoclingExtractor
from app.documents.recursive_chunker import RecursiveDocumentChunker

from app.extraction.extraction_service import (
    DocumentExtractionService
)
from app.security.audit import record_audit
from app.security.context import AuthContext


class DocumentIngestionService:

    def __init__(self, embedding_service, extraction_service=None):

        self.embedding_service = embedding_service

        self.extractor = DocumentExtractor()
        self.docling = DoclingExtractor()
        self.chunker = RecursiveDocumentChunker()
        self.extraction_service = extraction_service or DocumentExtractionService()

    def extract_content(self, path: Path) -> str:
        if path.suffix.lower() == ".pdf":
            return self.docling.extract(path)

        sections = self.extractor.extract(path)

        return "\n\n".join(
            section["content"]
            for section in sections
        )

    def ingest(
            self,
            path: Path,
            context: AuthContext,
            filename: str | None = None,
            visibility: str = "restricted"
    ) -> dict:

        path = Path(path)
        filename = Path(filename or path.name).name

        # 1. Extract text
        content = self.extract_content(path)

        if not content.strip():
            raise ValueError("No readable content found")

        if len(content) > 30000:
            raise ValueError("Document exceeds processing limit")

        # 2. Classify and extract business information
        extraction = self.extraction_service.extract(content)

        verified = self.extraction_service.validate_evidence(
            extraction,
            content
        )

        # 3. Prepare document metadata
        document_id = str(uuid4())

        title = (
                extraction.title or filename
        )[:255]

        # 4. Split into chunks
        chunks = self.chunker.split(content)

        if not chunks:
            raise ValueError("No chunks generated")

        # 5. Generate embeddings
        texts = [
            f"{title}\n{chunk}"
            for chunk in chunks
        ]

        embeddings = self.embedding_service.embed_batch(
            texts
        )

        # Create a document-level vector for
        # compatibility with our original search API
        document_embedding = np.mean(
            embeddings,
            axis=0
        )

        magnitude = np.linalg.norm(document_embedding)

        if magnitude == 0:
            raise ValueError("Invalid document embedding")

        document_embedding = (
                document_embedding / magnitude
        )

        # 6. Save everything
        self.save_document(
            document_id=document_id,
            title=title,
            filename=filename[:255],
            content=content,
            extraction=extraction,
            verified=verified,
            chunks=chunks,
            embeddings=embeddings,
            document_embedding=document_embedding,
            context=context,
            visibility=visibility,
        )

        return {
            "document_id": document_id,
            "title": title,
            "document_type": extraction.document_type,
            "chunk_count": len(chunks),
            "evidence_verified": verified,
            "status": "ready" if verified else "needs_review",
            "extracted_data": extraction.model_dump(
                mode="json"
            )
        }

    def save_document(
            self,
            document_id,
            title,
            filename,
            content,
            extraction,
            verified,
            chunks,
            embeddings,
            document_embedding,
            context,
            visibility,
    ):

        with SessionLocal.begin() as session:
            document = Document(
                id=document_id,
                organization_id=context.organization_id,
                owner_user_id=context.user_id,
                title=title,
                category=extraction.document_type,
                content=content,
                embedding_model=self.embedding_service.model_name,
                embedding=document_embedding.tolist(),
                visibility=visibility,
                processing_status="ready" if verified else "needs_review",
                review_status="verified" if verified else "needs_review",
                metadata_json={}
            )

            session.add(document)
            session.flush()

            intelligence = DocumentIntelligence(
                document_id=document_id,
                filename=filename,
                document_type=extraction.document_type,
                extracted_data=extraction.model_dump(
                    mode="json"
                ),
                evidence_verified=verified
            )

            session.add(intelligence)

            for index, (chunk, embedding) in enumerate(
                    zip(chunks, embeddings, strict=True)
            ):
                record = DocumentChunk(
                    id=f"{document_id}:{index}",
                    document_id=document_id,
                    chunk_index=index,
                    content=chunk,
                    embedding_model=self.embedding_service.model_name,
                    embedding=embedding.tolist()
                )

                session.add(record)

            record_audit(
                session,
                context,
                "document.uploaded",
                "document",
                document_id,
                {
                    "document_type": extraction.document_type,
                    "chunk_count": len(chunks),
                    "evidence_verified": verified,
                }
            )
