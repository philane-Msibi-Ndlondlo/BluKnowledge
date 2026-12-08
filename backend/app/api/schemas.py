
from pydantic import BaseModel, Field, ConfigDict

from app.rag.schemas import Citation


class SearchRequest(BaseModel):

    model_config = ConfigDict(
        str_strip_whitespace=True,
        extra="forbid"
    )

    query: str = Field(min_length=1, max_length=2000)
    k: int = Field(default=3, ge=1, le=50)
    category: str | None = None


class SearchResult(BaseModel):

    id: str
    title: str
    category: str
    content: str
    score: float


class SearchResponse(BaseModel):

    query: str
    results: list[SearchResult]
    duration: float


class AskRequest(BaseModel):

    model_config = ConfigDict(
        str_strip_whitespace=True,
        extra="forbid"
    )

    question: str = Field(min_length=1, max_length=4000)
    k: int = Field(default=3, ge=1, le=10)


class RetrievedSource(SearchResult):

    document_id: str
    chunk_index: int
    retrieval_score: float
    rerank_score: float


class AskResponse(BaseModel):

    answer: str
    citations: list[Citation]
    retrieved_sources: list[RetrievedSource]
    duration: float
