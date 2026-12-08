from sqlalchemy import select, delete

from app.database.connection import SessionLocal
from app.database.models import Document, DocumentChunk

from app.documents.recursive_chunker import (
    RecursiveDocumentChunker
)

from app.embeddings.local_embeddings import (
    LocalEmbeddingService
)


service = LocalEmbeddingService()
chunker = RecursiveDocumentChunker()


with SessionLocal.begin() as session:

    documents = session.scalars(
        select(Document)
    ).all()

    for document in documents:

        chunks = chunker.split(document.content)

        texts = [
            f"{document.title}\n{chunk}"
            for chunk in chunks
        ]

        embeddings = service.embed_batch(texts)

        session.execute(
            delete(DocumentChunk).where(
                DocumentChunk.document_id == document.id
            )
        )

        for index, (chunk, embedding) in enumerate(
            zip(chunks, embeddings, strict=True)
        ):

            record = DocumentChunk(
                id=f"{document.id}:{index}",
                document_id=document.id,
                chunk_index=index,
                content=chunk,
                embedding_model=service.model_name,
                embedding=embedding.tolist()
            )

            session.add(record)

        print(
            f"Indexed {document.title}: "
            f"{len(chunks)} chunks"
        )