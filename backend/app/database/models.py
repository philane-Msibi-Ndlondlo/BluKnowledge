from sqlalchemy import String, Text
from sqlalchemy.orm import Mapped, mapped_column
from pgvector.sqlalchemy import VECTOR

from app.database.connection import Base


class Document(Base):

    __tablename__ = "documents"

    id: Mapped[str] = mapped_column(
        String(50), primary_key=True
    )

    title: Mapped[str] = mapped_column(String(255))

    category: Mapped[str] = mapped_column(String(100))

    content: Mapped[str] = mapped_column(Text)

    embedding_model: Mapped[str] = mapped_column(
        String(255)
    )

    embedding: Mapped[list[float]] = mapped_column(
        VECTOR(384)
    )

from sqlalchemy import ForeignKey, Integer, UniqueConstraint


class DocumentChunk(Base):

    __tablename__ = "document_chunks"

    __table_args__ = (
        UniqueConstraint("document_id", "chunk_index"),
    )

    id: Mapped[str] = mapped_column(
        String(100), primary_key=True
    )

    document_id: Mapped[str] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE")
    )

    chunk_index: Mapped[int] = mapped_column(Integer)

    content: Mapped[str] = mapped_column(Text)

    embedding_model: Mapped[str] = mapped_column(
        String(255)
    )

    embedding: Mapped[list[float]] = mapped_column(
        VECTOR(384)
    )

