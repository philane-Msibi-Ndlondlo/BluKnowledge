from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.rag.schemas import Citation


class StrictModel(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")


class SearchRequest(StrictModel):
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


class AskRequest(StrictModel):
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


class DocumentSummary(BaseModel):
    id: str
    title: str
    category: str
    filename: str | None
    visibility: Literal["organization", "restricted"]
    processing_status: Literal[
        "uploaded", "queued", "parsing", "extracting", "embedding", "indexing",
        "ready", "needs_review", "failed", "cancelled"
    ]
    review_status: Literal["verified", "needs_review"]
    evidence_verified: bool
    owner_user_id: str | None
    metadata: dict
    created_at: datetime
    updated_at: datetime


class DocumentListResponse(BaseModel):
    items: list[DocumentSummary]
    total: int
    page: int
    page_size: int
    pages: int


class DocumentChunkResponse(BaseModel):
    id: str
    chunk_index: int
    content: str


class DocumentDetail(DocumentSummary):
    document_type: str | None
    extracted_data: dict | None
    classification_evidence: str | None
    chunk_count: int
    can_manage: bool


class DocumentTextResponse(BaseModel):
    document_id: str
    content: str


class DocumentChunksResponse(BaseModel):
    document_id: str
    items: list[DocumentChunkResponse]
    total: int


class DocumentExtractionResponse(BaseModel):
    document_id: str
    document_type: str | None
    evidence_verified: bool
    extracted_data: dict | None


class DocumentUpdate(StrictModel):
    title: str | None = Field(default=None, min_length=1, max_length=255)
    category: str | None = Field(default=None, min_length=1, max_length=100)
    visibility: Literal["organization", "restricted"] | None = None
    metadata: dict | None = None


class AccessGrantRequest(StrictModel):
    user_id: str = Field(min_length=1, max_length=64)
    permission: Literal["view", "manage"] = "view"


class AccessGrantResponse(BaseModel):
    user_id: str
    permission: Literal["view", "manage"]
    created_at: datetime


class CollectionCreate(StrictModel):
    name: str = Field(min_length=1, max_length=255)
    description: str | None = Field(default=None, max_length=4000)


class CollectionUpdate(StrictModel):
    name: str | None = Field(default=None, min_length=1, max_length=255)
    description: str | None = Field(default=None, max_length=4000)


class CollectionSummary(BaseModel):
    id: str
    name: str
    description: str | None
    created_by_user_id: str
    document_count: int
    can_manage: bool
    created_at: datetime
    updated_at: datetime


class CollectionListResponse(BaseModel):
    items: list[CollectionSummary]
    total: int


class DashboardStats(BaseModel):
    total_documents: int
    verified_documents: int
    needs_review_documents: int
    restricted_documents: int
    collections: int
    processing_documents: int
    failed_documents: int


class UploadAccepted(BaseModel):
    document_id: str
    job_id: str
    status: Literal["uploaded", "queued", "parsing", "extracting", "embedding", "indexing", "ready", "needs_review", "failed", "cancelled"]
    duplicate: bool


class ProcessingJobResponse(BaseModel):
    id: str
    document_id: str
    filename: str | None
    state: Literal["uploaded", "queued", "parsing", "extracting", "embedding", "indexing", "ready", "needs_review", "failed", "cancelled"]
    attempt_count: int
    max_attempts: int
    model_call_attempts: int
    model_input_tokens: int | None
    model_output_tokens: int | None
    processing_duration_ms: int | None
    model_duration_ms: int | None
    failure_code: str | None
    failure_message: str | None
    cancel_requested: bool
    processing_revision: int
    stage_timestamps: dict[str, str]
    enqueued_at: datetime | None
    started_at: datetime | None
    completed_at: datetime | None
    created_at: datetime
    updated_at: datetime


class ProcessingJobListResponse(BaseModel):
    items: list[ProcessingJobResponse]
    total: int


class WorkspaceSettingsResponse(BaseModel):
    organization_id: str
    organization_name: str
    user_id: str
    role: Literal["administrator", "member", "viewer"]


class ConversationCreate(StrictModel):
    title: str | None = Field(default=None, min_length=1, max_length=160)


class ConversationUpdate(StrictModel):
    title: str = Field(min_length=1, max_length=160)


class ConversationSummary(BaseModel):
    id: str
    title: str
    message_count: int
    last_message_at: datetime | None
    created_at: datetime
    updated_at: datetime


class ConversationListResponse(BaseModel):
    items: list[ConversationSummary]
    total: int
    page: int
    page_size: int
    pages: int


class ConversationCitationResponse(BaseModel):
    id: str
    source_id: str
    document_id: str | None
    document_title: str
    chunk_index: int
    quote: str
    page_number: int | None
    section: str | None


class FeedbackResponse(BaseModel):
    category: Literal["helpful", "unhelpful", "incorrect_answer", "missing_information", "incorrect_citation"]
    comment: str | None


class ConversationMessageResponse(BaseModel):
    id: str
    sequence: int
    role: Literal["user", "assistant"]
    content: str
    status: Literal["pending", "completed", "insufficient", "citation_failed", "failed", "cancelled"]
    model: str | None
    prompt_version: str | None
    retrieval_query: str | None
    rewrite_performed: bool
    duration_ms: int | None
    redacted: bool
    citations: list[ConversationCitationResponse]
    feedback: FeedbackResponse | None
    created_at: datetime


class ConversationDetail(ConversationSummary):
    messages: list[ConversationMessageResponse]


class ConversationMessageCreate(StrictModel):
    question: str = Field(min_length=1, max_length=4000)
    k: int = Field(default=5, ge=1, le=10)


class FeedbackCreate(StrictModel):
    category: Literal["helpful", "unhelpful", "incorrect_answer", "missing_information", "incorrect_citation"]
    comment: str | None = Field(default=None, max_length=2000)


class AIAnalyticsResponse(BaseModel):
    questions: int
    executions: int
    statuses: dict[str, int]
    latency_ms: dict[str, float | None]
    tokens: dict[str, int | None]
    estimated_cost_usd: str | None
    unknown_cost_executions: int
    models: dict[str, int]
    feedback: dict[str, int]
    stage_latency_ms: dict[str, dict[str, float | None]]
    processing: dict
    retrieval_evaluation: dict | None
    accuracy_claimed: bool
