import logging
import os
from time import perf_counter
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Form, Header, HTTPException, Query, Request, Response, UploadFile, status
from fastapi.responses import RedirectResponse
from sqlalchemy.exc import IntegrityError
from sqlalchemy import text
from redis import Redis

from app.api.schemas import (
    AccessGrantRequest,
    AccessGrantResponse,
    AskRequest,
    AskResponse,
    CollectionCreate,
    CollectionListResponse,
    CollectionSummary,
    CollectionUpdate,
    ConversationCreate,
    ConversationDetail,
    ConversationListResponse,
    ConversationMessageCreate,
    ConversationMessageResponse,
    ConversationSummary,
    ConversationUpdate,
    ConversationCitationResponse,
    FeedbackCreate,
    FeedbackResponse,
    AIAnalyticsResponse,
    DashboardStats,
    DocumentChunksResponse,
    DocumentDetail,
    DocumentExtractionResponse,
    DocumentListResponse,
    DocumentTextResponse,
    DocumentUpdate,
    ProcessingJobListResponse,
    ProcessingJobResponse,
    SearchRequest,
    SearchResponse,
    UploadAccepted,
    WorkspaceSettingsResponse,
)
from app.documents.file_validation import FileValidationError, validate_upload
from app.documents.processing import ProcessingJobService
from app.documents.service import CollectionService, DocumentService
from app.conversations.analytics import AnalyticsService
from app.security.auth import AuthDependency, require_roles
from app.security.context import AppRole, AuthContext
from app.security.rate_limit import enforce_rate_limit
from app.storage import StorageError
from app.database.connection import engine

logger = logging.getLogger(__name__)
router = APIRouter()
documents = DocumentService()
collections = CollectionService()
jobs = ProcessingJobService()
analytics = AnalyticsService()


@router.get("/health")
def health():
    return {"status": "healthy"}


@router.get("/health/live")
def liveness():
    return {"status": "alive"}


@router.get("/health/ready")
def readiness():
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
        client = Redis.from_url(
            os.getenv("REDIS_URL", "redis://127.0.0.1:6379/0"),
            socket_connect_timeout=1,
            socket_timeout=1,
        )
        client.ping()
    except Exception as exc:
        logger.warning("Readiness dependency unavailable", extra={"failure_type": type(exc).__name__})
        raise HTTPException(status_code=503, detail="Service is not ready") from exc
    return {"status": "ready"}


@router.post("/search", response_model=SearchResponse)
def search(body: SearchRequest, request: Request, context: AuthDependency):
    enforce_rate_limit(context, "search", int(os.getenv("SEARCH_REQUESTS_PER_MINUTE", "60")))
    start = perf_counter()
    results = request.app.state.search_engine.search(
        query=body.query,
        context=context,
        k=body.k,
        category=body.category,
    )
    return SearchResponse(query=body.query, results=results, duration=round(perf_counter() - start, 4))


@router.post("/ask", response_model=AskResponse)
def ask(body: AskRequest, request: Request, context: AuthDependency):
    enforce_rate_limit(context, "ai", int(os.getenv("AI_REQUESTS_PER_MINUTE", "10")))
    start = perf_counter()
    result = request.app.state.rag_service.ask(question=body.question, context=context, k=body.k)
    return AskResponse(**result, duration=round(perf_counter() - start, 4))


@router.post("/conversations", response_model=ConversationSummary, status_code=status.HTTP_201_CREATED)
def create_conversation(body: ConversationCreate, request: Request, context: AuthDependency):
    return request.app.state.conversation_service.create(context, body.title)


@router.get("/conversations", response_model=ConversationListResponse)
def list_conversations(
    request: Request,
    context: AuthDependency,
    search: str | None = Query(default=None, max_length=160),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
):
    return request.app.state.conversation_service.list(context, search=search, page=page, page_size=page_size)


@router.get("/conversations/{conversation_id}", response_model=ConversationDetail)
def get_conversation(conversation_id: str, request: Request, context: AuthDependency):
    return request.app.state.conversation_service.get(context, conversation_id)


@router.patch("/conversations/{conversation_id}", response_model=ConversationDetail)
def update_conversation(conversation_id: str, body: ConversationUpdate, request: Request, context: AuthDependency):
    return request.app.state.conversation_service.rename(context, conversation_id, body.title)


@router.delete("/conversations/{conversation_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_conversation(conversation_id: str, request: Request, context: AuthDependency):
    request.app.state.conversation_service.delete(context, conversation_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/conversations/{conversation_id}/messages", response_model=ConversationMessageResponse)
def create_conversation_message(
    conversation_id: str,
    body: ConversationMessageCreate,
    request: Request,
    context: AuthDependency,
    idempotency_key: str = Header(alias="Idempotency-Key", min_length=8, max_length=128),
):
    enforce_rate_limit(context, "ai", int(os.getenv("AI_REQUESTS_PER_MINUTE", "10")))
    try:
        return request.app.state.conversation_service.ask(
            context, conversation_id, body.question, body.k, idempotency_key
        )
    except HTTPException:
        raise
    except (RuntimeError, ValueError) as exc:
        logger.warning("Conversation generation failed", extra={"failure_type": type(exc).__name__})
        raise HTTPException(status_code=503, detail="The grounded answer could not be completed") from exc


@router.get(
    "/conversations/{conversation_id}/citations/{citation_id}",
    response_model=ConversationCitationResponse,
)
def get_conversation_citation(conversation_id: str, citation_id: str, request: Request, context: AuthDependency):
    return request.app.state.conversation_service.citation(context, conversation_id, citation_id)


@router.put(
    "/conversations/{conversation_id}/messages/{message_id}/feedback",
    response_model=FeedbackResponse,
)
def set_message_feedback(
    conversation_id: str,
    message_id: str,
    body: FeedbackCreate,
    request: Request,
    context: AuthDependency,
):
    return request.app.state.conversation_service.feedback(
        context, conversation_id, message_id, body.category, body.comment
    )


@router.get("/analytics/ai", response_model=AIAnalyticsResponse)
def ai_analytics(
    context: AuthContext = Depends(require_roles(AppRole.ADMINISTRATOR)),
):
    return analytics.get(context)


@router.post("/documents/upload", response_model=UploadAccepted, status_code=status.HTTP_202_ACCEPTED)
def upload_document(
    request: Request,
    context: AuthContext = Depends(require_roles(AppRole.ADMINISTRATOR, AppRole.MEMBER)),
    file: UploadFile = File(...),
    visibility: str = Form("restricted"),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key", max_length=128),
):
    enforce_rate_limit(context, "upload", int(os.getenv("UPLOAD_REQUESTS_PER_MINUTE", "10")))
    if visibility not in {"organization", "restricted"}:
        raise HTTPException(status_code=422, detail="Invalid document visibility")
    max_size = int(os.getenv("MAX_UPLOAD_BYTES", str(10 * 1024 * 1024)))
    content = file.file.read(max_size + 1)
    try:
        validated = validate_upload(file.filename or "", content, file.content_type)
        result = request.app.state.upload_service.create_upload(validated, context, visibility, idempotency_key)
        return result
    except FileValidationError as exc:
        code = 413 if exc.code == "file_too_large" else 415 if exc.code in {"unsupported_type", "content_mismatch", "media_type_mismatch", "invalid_package"} else 400
        raise HTTPException(status_code=code, detail=str(exc)) from exc
    except StorageError as exc:
        logger.warning("Document storage unavailable", extra={"failure_type": type(exc).__name__})
        raise HTTPException(status_code=503, detail="Document storage is temporarily unavailable") from exc


@router.get("/processing/jobs", response_model=ProcessingJobListResponse)
def list_processing_jobs(
    context: AuthDependency,
    state: str | None = Query(default=None, max_length=20),
    limit: int = Query(default=100, ge=1, le=200),
):
    return jobs.list_jobs(context, state=state, limit=limit)


@router.get("/processing/jobs/{job_id}", response_model=ProcessingJobResponse)
def get_processing_job(job_id: str, context: AuthDependency):
    return jobs.get_job(context, job_id)


@router.post("/processing/jobs/{job_id}/retry", response_model=ProcessingJobResponse, status_code=status.HTTP_202_ACCEPTED)
def retry_processing_job(job_id: str, context: AuthDependency):
    result = jobs.retry(context, job_id)
    return result


@router.post("/processing/jobs/{job_id}/cancel", response_model=ProcessingJobResponse)
def cancel_processing_job(job_id: str, request: Request, context: AuthDependency):
    result = jobs.cancel(context, job_id)
    if result["state"] == "cancelled":
        object_key = jobs.abandon_original(context, job_id)
        if object_key:
            try:
                request.app.state.object_storage.delete(object_key)
            except StorageError:
                logger.error("Cancelled job left a private orphan object", extra={"job_id": job_id})
    return result


@router.get("/documents", response_model=DocumentListResponse)
def list_documents(
    context: AuthDependency,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    query: str | None = Query(None, max_length=255),
    category: str | None = Query(None, max_length=100),
    processing_status: str | None = Query(None),
    review_status: str | None = Query(None),
    visibility: str | None = Query(None),
    sort_by: str = Query("created_at", pattern="^(created_at|updated_at|title|category)$"),
    sort_order: str = Query("desc", pattern="^(asc|desc)$"),
):
    return documents.list_documents(
        context,
        page=page,
        page_size=page_size,
        query=query,
        category=category,
        processing_status=processing_status,
        review_status=review_status,
        visibility=visibility,
        sort_by=sort_by,
        sort_order=sort_order,
    )


@router.get("/documents/stats", response_model=DashboardStats)
def document_stats(context: AuthDependency):
    return documents.dashboard_stats(context)


@router.get("/documents/{document_id}", response_model=DocumentDetail)
def get_document(document_id: str, context: AuthDependency):
    return documents.get_document(context, document_id)


@router.get("/documents/{document_id}/text", response_model=DocumentTextResponse)
def get_document_text(document_id: str, context: AuthDependency):
    return documents.get_text(context, document_id)


@router.get("/documents/{document_id}/chunks", response_model=DocumentChunksResponse)
def get_document_chunks(document_id: str, context: AuthDependency):
    return documents.get_chunks(context, document_id)


@router.get("/documents/{document_id}/extraction", response_model=DocumentExtractionResponse)
def get_document_extraction(document_id: str, context: AuthDependency):
    return documents.get_extraction(context, document_id)


@router.get("/documents/{document_id}/download")
def download_document(document_id: str, request: Request, context: AuthDependency):
    file_record = documents.get_original_file(context, document_id)
    try:
        expires_seconds = max(1, min(int(os.getenv("R2_PRESIGNED_URL_SECONDS", "300")), 900))
        signed_url = request.app.state.object_storage.presign_download(
            file_record["object_key"], expires_seconds=expires_seconds
        )
        if signed_url:
            return RedirectResponse(signed_url, status_code=status.HTTP_307_TEMPORARY_REDIRECT)
        content = request.app.state.object_storage.read_bytes(file_record["object_key"])
    except StorageError as exc:
        raise HTTPException(status_code=503, detail="Original file is temporarily unavailable") from exc
    filename = quote(file_record["filename"], safe="")
    return Response(
        content=content,
        media_type=file_record["media_type"],
        headers={
            "Content-Disposition": f"attachment; filename*=UTF-8''{filename}",
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.patch("/documents/{document_id}", response_model=DocumentDetail)
def update_document(document_id: str, body: DocumentUpdate, context: AuthDependency):
    changes = body.model_dump(exclude_unset=True)
    if not changes:
        return documents.get_document(context, document_id)
    return documents.update_document(context, document_id, changes)


@router.delete("/documents/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_document(document_id: str, request: Request, context: AuthDependency):
    object_key = documents.delete_document(context, document_id)
    if object_key:
        try:
            request.app.state.object_storage.delete(object_key)
        except StorageError:
            logger.error("Deleted document left a private orphan object", extra={"document_id": document_id})
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/documents/{document_id}/grants", response_model=list[AccessGrantResponse])
def list_document_grants(document_id: str, context: AuthDependency):
    return documents.list_grants(context, document_id)


@router.put("/documents/{document_id}/grants", response_model=AccessGrantResponse)
def set_document_grant(document_id: str, body: AccessGrantRequest, context: AuthDependency):
    return documents.set_grant(context, document_id, body.user_id, body.permission)


@router.delete("/documents/{document_id}/grants/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_document_grant(document_id: str, user_id: str, context: AuthDependency):
    documents.remove_grant(context, document_id, user_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/collections", response_model=CollectionListResponse)
def list_collections(context: AuthDependency):
    return collections.list_collections(context)


@router.post("/collections", response_model=CollectionSummary, status_code=status.HTTP_201_CREATED)
def create_collection(body: CollectionCreate, context: AuthDependency):
    try:
        return collections.create_collection(context, body.name, body.description)
    except IntegrityError as exc:
        raise HTTPException(status_code=409, detail="A collection with this name already exists") from exc


@router.patch("/collections/{collection_id}", response_model=CollectionSummary)
def update_collection(collection_id: str, body: CollectionUpdate, context: AuthDependency):
    return collections.update_collection(context, collection_id, body.model_dump(exclude_unset=True))


@router.delete("/collections/{collection_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_collection(collection_id: str, context: AuthDependency):
    collections.delete_collection(context, collection_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.put("/collections/{collection_id}/documents/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
def add_collection_document(collection_id: str, document_id: str, context: AuthDependency):
    collections.add_document(context, collection_id, document_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.delete("/collections/{collection_id}/documents/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_collection_document(collection_id: str, document_id: str, context: AuthDependency):
    collections.remove_document(context, collection_id, document_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.put("/collections/{collection_id}/grants", response_model=AccessGrantResponse)
def set_collection_grant(collection_id: str, body: AccessGrantRequest, context: AuthDependency):
    return collections.set_grant(context, collection_id, body.user_id, body.permission)


@router.get("/collections/{collection_id}/grants", response_model=list[AccessGrantResponse])
def list_collection_grants(collection_id: str, context: AuthDependency):
    return collections.list_grants(context, collection_id)


@router.delete("/collections/{collection_id}/grants/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_collection_grant(collection_id: str, user_id: str, context: AuthDependency):
    collections.remove_grant(context, collection_id, user_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/settings/workspace", response_model=WorkspaceSettingsResponse)
def workspace_settings(context: AuthDependency):
    return collections.workspace_settings(context)
