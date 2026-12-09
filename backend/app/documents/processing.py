from __future__ import annotations

import hashlib
import logging
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter
from uuid import uuid4

import numpy as np
from fastapi import HTTPException, status
from sqlalchemy import delete, func, or_, select
from sqlalchemy.exc import IntegrityError

from app.database.connection import SessionLocal
from app.database.models import (
    Document,
    DocumentChunk,
    DocumentFile,
    DocumentIntelligence,
    OrganizationMembership,
    ProcessingJob,
    ProcessingJobAttempt,
    TaskOutbox,
)
from app.documents.file_validation import ValidatedUpload
from app.documents.ingestion_service import DocumentIngestionService
from app.extraction.schemas import DocumentExtraction
from app.security.audit import record_audit
from app.security.context import AuthContext
from app.security.policies import document_manage_clause
from app.storage import ObjectStorage, StorageError

logger = logging.getLogger(__name__)
PUBLISHED_STATES = {"ready", "needs_review"}
ACTIVE_STATES = {"parsing", "extracting", "embedding", "indexing"}
TERMINAL_STATES = PUBLISHED_STATES | {"failed", "cancelled"}


class RetryableProcessingError(RuntimeError):
    pass


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _safe_failure(code: str) -> str:
    return {
        "storage_unavailable": "The stored original is temporarily unavailable.",
        "no_readable_content": "No readable content was found.",
        "processing_limit": "The document exceeds the processing limit.",
        "extraction_failed": "Document intelligence extraction did not complete.",
        "model_call_recovery_required": "Processing stopped after an ambiguous model call and requires manual review.",
        "embedding_failed": "Document embedding did not complete.",
        "publish_failed": "The completed index could not be published.",
        "worker_lost": "The worker stopped before processing completed.",
        "cancelled": "Processing was cancelled.",
        "unexpected_failure": "Document processing did not complete.",
    }.get(code, "Document processing did not complete.")


def _job_response(job: ProcessingJob, filename: str | None = None) -> dict:
    return {
        "id": job.id,
        "document_id": job.document_id,
        "filename": filename,
        "state": job.state,
        "attempt_count": job.attempt_count,
        "max_attempts": job.max_attempts,
        "model_call_attempts": job.model_call_attempts,
        "model_input_tokens": job.model_input_tokens,
        "model_output_tokens": job.model_output_tokens,
        "processing_duration_ms": job.processing_duration_ms,
        "model_duration_ms": (job.intermediate_json or {}).get("model_duration_ms"),
        "failure_code": job.failure_code,
        "failure_message": job.failure_message,
        "cancel_requested": job.cancel_requested,
        "processing_revision": job.processing_revision,
        "stage_timestamps": (job.intermediate_json or {}).get("stage_timestamps", {}),
        "enqueued_at": job.enqueued_at,
        "started_at": job.started_at,
        "completed_at": job.completed_at,
        "created_at": job.created_at,
        "updated_at": job.updated_at,
    }


class AsyncUploadService:
    def __init__(self, storage: ObjectStorage):
        self.storage = storage

    def create_upload(
        self,
        upload: ValidatedUpload,
        context: AuthContext,
        visibility: str,
        idempotency_key: str | None,
    ) -> dict:
        normalized_key = idempotency_key.strip()[:128] if idempotency_key and idempotency_key.strip() else None
        identity_source = f"{context.organization_id}\0{context.user_id}\0{visibility}\0{upload.checksum_sha256}"
        upload_identity = hashlib.sha256(identity_source.encode("utf-8")).hexdigest()
        existing = self._find_existing(context, upload_identity, normalized_key)
        if existing:
            return existing
        self._release_cancelled_identity(upload_identity)

        document_id = str(uuid4())
        job_id = str(uuid4())
        organization_key = hashlib.sha256(context.organization_id.encode("utf-8")).hexdigest()[:32]
        object_key = f"organizations/{organization_key}/documents/{document_id}/original{upload.extension}"
        self.storage.put_bytes(object_key, upload.content, upload.media_type)

        model_name = os.getenv("LOCAL_EMBEDDING_MODEL", "sentence-transformers/all-MiniLM-L6-v2")
        try:
            with SessionLocal.begin() as session:
                document = Document(
                    id=document_id,
                    organization_id=context.organization_id,
                    owner_user_id=context.user_id,
                    title=Path(upload.filename).stem[:255] or upload.filename,
                    category="other",
                    content="",
                    embedding_model=model_name,
                    embedding=[0.0] * 384,
                    visibility=visibility,
                    processing_status="uploaded",
                    review_status="needs_review",
                    processing_revision=1,
                    metadata_json={"original_available": True},
                )
                session.add(document)
                session.flush()
                session.add(DocumentFile(
                    document_id=document_id,
                    organization_id=context.organization_id,
                    object_key=object_key,
                    original_filename=upload.filename,
                    media_type=upload.media_type,
                    extension=upload.extension,
                    size_bytes=upload.size_bytes,
                    checksum_sha256=upload.checksum_sha256,
                    storage_provider=self.storage.provider_name,
                ))
                session.add(ProcessingJob(
                    id=job_id,
                    document_id=document_id,
                    organization_id=context.organization_id,
                    uploader_user_id=context.user_id,
                    visibility=visibility,
                    checksum_sha256=upload.checksum_sha256,
                    upload_identity=upload_identity,
                    idempotency_key=normalized_key,
                    state="uploaded",
                    max_attempts=max(1, min(int(os.getenv("MAX_PROCESSING_ATTEMPTS", "3")), 10)),
                    max_model_calls=max(1, min(int(os.getenv("MAX_MODEL_CALLS_PER_JOB", "1")), 3)),
                    processing_revision=1,
                    intermediate_json={"stage_timestamps": {"uploaded": _utcnow().isoformat()}},
                ))
                session.add(TaskOutbox(
                    id=str(uuid4()),
                    job_id=job_id,
                    event_type="process_document",
                    payload_json={"job_id": job_id},
                ))
                record_audit(session, context, "document.upload_accepted", "document", document_id, {
                    "job_id": job_id,
                    "size_bytes": upload.size_bytes,
                    "storage_provider": self.storage.provider_name,
                    "visibility": visibility,
                })
        except IntegrityError:
            self.storage.delete(object_key)
            existing = self._find_existing(context, upload_identity, normalized_key)
            if existing:
                return existing
            raise
        except Exception:
            self.storage.delete(object_key)
            raise
        return {"document_id": document_id, "job_id": job_id, "status": "uploaded", "duplicate": False}

    def _find_existing(self, context: AuthContext, upload_identity: str, idempotency_key: str | None) -> dict | None:
        with SessionLocal() as session:
            filters = [ProcessingJob.upload_identity == upload_identity]
            if idempotency_key:
                filters.append(
                    (ProcessingJob.organization_id == context.organization_id)
                    & (ProcessingJob.uploader_user_id == context.user_id)
                    & (ProcessingJob.idempotency_key == idempotency_key)
                )
            job = session.execute(select(ProcessingJob).where(or_(*filters)).order_by(ProcessingJob.created_at.desc())).scalars().first()
            if job is None:
                return None
            if job.state == "cancelled":
                return None
            return {"document_id": job.document_id, "job_id": job.id, "status": job.state, "duplicate": True}

    @staticmethod
    def _release_cancelled_identity(upload_identity: str) -> None:
        with SessionLocal.begin() as session:
            jobs = session.execute(
                select(ProcessingJob)
                .where(ProcessingJob.upload_identity == upload_identity, ProcessingJob.state == "cancelled")
                .with_for_update()
            ).scalars().all()
            for job in jobs:
                job.upload_identity = hashlib.sha256(f"{upload_identity}:{job.id}:cancelled".encode("utf-8")).hexdigest()


class ProcessingJobService:
    def _get(self, session, context: AuthContext, job_id: str) -> ProcessingJob:
        job = session.execute(
            select(ProcessingJob)
            .join(Document, Document.id == ProcessingJob.document_id)
            .where(ProcessingJob.id == job_id, document_manage_clause(context))
        ).scalar_one_or_none()
        if job is None:
            raise HTTPException(status_code=404, detail="Processing job not found")
        return job

    def list_jobs(self, context: AuthContext, state: str | None = None, limit: int = 100) -> dict:
        with SessionLocal() as session:
            statement = (
                select(ProcessingJob, DocumentFile.original_filename)
                .join(Document, Document.id == ProcessingJob.document_id)
                .outerjoin(DocumentFile, DocumentFile.document_id == ProcessingJob.document_id)
                .where(document_manage_clause(context))
                .order_by(ProcessingJob.created_at.desc())
                .limit(limit)
            )
            if state:
                statement = statement.where(ProcessingJob.state == state)
            rows = session.execute(statement).all()
            return {"items": [_job_response(job, filename) for job, filename in rows], "total": len(rows)}

    def get_job(self, context: AuthContext, job_id: str) -> dict:
        with SessionLocal() as session:
            job = self._get(session, context, job_id)
            filename = session.scalar(select(DocumentFile.original_filename).where(DocumentFile.document_id == job.document_id))
            return _job_response(job, filename)

    def cancel(self, context: AuthContext, job_id: str) -> dict:
        with SessionLocal.begin() as session:
            job = self._get(session, context, job_id)
            if job.state in PUBLISHED_STATES | {"failed", "cancelled"}:
                raise HTTPException(status_code=409, detail="Job cannot be cancelled in its current state")
            job.cancel_requested = True
            if job.state in {"uploaded", "queued"}:
                job.state = "cancelled"
                job.completed_at = func.now()
                document = session.get(Document, job.document_id)
                if document:
                    document.processing_status = "cancelled"
                session.execute(delete(TaskOutbox).where(TaskOutbox.job_id == job.id, TaskOutbox.published_at.is_(None)))
            record_audit(session, context, "processing.cancelled", "processing_job", job.id, {"document_id": job.document_id})
        return self.get_job(context, job_id)

    def retry(self, context: AuthContext, job_id: str) -> dict:
        with SessionLocal.begin() as session:
            job = self._get(session, context, job_id)
            if job.state != "failed":
                raise HTTPException(status_code=409, detail="Only failed jobs can be retried")
            if job.model_call_attempts >= job.max_model_calls and not job.intermediate_json.get("extraction"):
                raise HTTPException(status_code=409, detail="Manual review is required before another model call")
            job.state = "uploaded"
            job.cancel_requested = False
            job.failure_code = None
            job.failure_message = None
            job.completed_at = None
            document = session.get(Document, job.document_id)
            if document:
                document.processing_status = "uploaded"
            session.execute(delete(TaskOutbox).where(TaskOutbox.job_id == job.id, TaskOutbox.published_at.is_(None)))
            session.add(TaskOutbox(id=str(uuid4()), job_id=job.id, event_type="process_document", payload_json={"job_id": job.id}))
            record_audit(session, context, "processing.retried", "processing_job", job.id, {"document_id": job.document_id})
        return self.get_job(context, job_id)

    def abandon_original(self, context: AuthContext, job_id: str) -> str | None:
        with SessionLocal.begin() as session:
            job = self._get(session, context, job_id)
            if job.state != "cancelled":
                return None
            file_record = session.get(DocumentFile, job.document_id)
            if file_record is None:
                return None
            object_key = file_record.object_key
            document = session.get(Document, job.document_id)
            if document:
                document.metadata_json = {**(document.metadata_json or {}), "original_available": False}
            session.delete(file_record)
            return object_key


class DocumentProcessor:
    def __init__(self, storage: ObjectStorage, ingestion: DocumentIngestionService):
        self.storage = storage
        self.ingestion = ingestion

    def process(self, job_id: str, worker_execution_id: str) -> dict:
        started = perf_counter()
        logger.info("processing.started", extra={"job_id": job_id, "worker_execution_id": worker_execution_id})
        attempt_id, attempt_number = self._start(job_id, worker_execution_id)
        if attempt_id is None:
            return {"job_id": job_id, "status": "ignored"}
        model_attempted = False
        try:
            job, file_record = self._load(job_id)
            self._ensure_not_cancelled(job_id)
            self._stage(job_id, "parsing")
            try:
                content_bytes = self.storage.read_bytes(file_record.object_key)
            except StorageError as exc:
                raise RetryableProcessingError("storage_unavailable") from exc
            with TemporaryDirectory() as directory:
                path = Path(directory) / f"original{file_record.extension}"
                path.write_bytes(content_bytes)
                content = self.ingestion.extract_content(path)
            if not content.strip():
                raise ValueError("no_readable_content")
            if len(content) > int(os.getenv("MAX_EXTRACTED_CHARACTERS", "30000")):
                raise ValueError("processing_limit")

            self._ensure_not_cancelled(job_id)
            extraction_data = job.intermediate_json.get("extraction")
            if extraction_data:
                extraction = DocumentExtraction.model_validate(extraction_data)
            else:
                if job.model_call_attempts >= job.max_model_calls:
                    raise RuntimeError("model_call_recovery_required")
                self._stage(job_id, "extracting", increment_model=True)
                model_attempted = True
                model_started = perf_counter()
                extraction = self.ingestion.extraction_service.extract(content)
                self._save_intermediate(job_id, extraction, int((perf_counter() - model_started) * 1000))
            verified = self.ingestion.extraction_service.validate_evidence(extraction, content)

            self._ensure_not_cancelled(job_id)
            self._stage(job_id, "embedding")
            title = (extraction.title or file_record.original_filename)[:255]
            chunks = self.ingestion.chunker.split(content)
            if not chunks:
                raise ValueError("no_readable_content")
            try:
                embeddings = self.ingestion.embedding_service.embed_batch([f"{title}\n{chunk}" for chunk in chunks])
            except Exception as exc:
                raise RetryableProcessingError("embedding_failed") from exc
            document_embedding = np.mean(embeddings, axis=0)
            magnitude = np.linalg.norm(document_embedding)
            if magnitude == 0:
                raise ValueError("embedding_failed")
            document_embedding = document_embedding / magnitude

            self._ensure_not_cancelled(job_id)
            self._stage(job_id, "indexing")
            final_state = "ready" if verified else "needs_review"
            self._publish(
                job_id, attempt_id, title, content, extraction, verified, chunks,
                embeddings, document_embedding.tolist(), final_state,
                int((perf_counter() - started) * 1000),
            )
            logger.info("processing.completed", extra={"job_id": job_id, "state": final_state, "chunk_count": len(chunks)})
            return {"job_id": job_id, "status": final_state, "chunk_count": len(chunks)}
        except RetryableProcessingError as exc:
            retryable = self._can_retry(job_id, model_attempted=False)
            self._fail(job_id, attempt_id, str(exc), retryable, int((perf_counter() - started) * 1000))
            if retryable:
                raise
            return {"job_id": job_id, "status": "failed"}
        except ValueError as exc:
            code = str(exc) if str(exc) in {"no_readable_content", "processing_limit", "embedding_failed", "cancelled"} else "unexpected_failure"
            self._fail(job_id, attempt_id, code, False, int((perf_counter() - started) * 1000))
            if code == "cancelled":
                self._cleanup_cancelled_original(job_id)
            return {"job_id": job_id, "status": "cancelled" if code == "cancelled" else "failed"}
        except Exception as exc:
            code = "model_call_recovery_required" if model_attempted else (str(exc) if str(exc) == "model_call_recovery_required" else "unexpected_failure")
            logger.exception("Processing job failed", extra={"job_id": job_id, "failure_code": code})
            self._fail(job_id, attempt_id, code, False, int((perf_counter() - started) * 1000))
            return {"job_id": job_id, "status": "failed"}

    def _start(self, job_id: str, worker_execution_id: str) -> tuple[str | None, int | None]:
        with SessionLocal.begin() as session:
            job = session.execute(select(ProcessingJob).where(ProcessingJob.id == job_id).with_for_update()).scalar_one_or_none()
            if job is None or job.state in PUBLISHED_STATES | {"cancelled"} or job.cancel_requested:
                return None, None
            if job.state in ACTIVE_STATES:
                return None, None
            job.attempt_count += 1
            job.worker_execution_id = worker_execution_id
            job.started_at = job.started_at or func.now()
            job.state = "parsing"
            job.failure_code = None
            job.failure_message = None
            document = session.get(Document, job.document_id)
            if document:
                document.processing_status = "parsing"
            attempt_id = str(uuid4())
            session.add(ProcessingJobAttempt(
                id=attempt_id,
                job_id=job.id,
                attempt_number=job.attempt_count,
                worker_execution_id=worker_execution_id,
                state="parsing",
            ))
            return attempt_id, job.attempt_count

    def _load(self, job_id: str) -> tuple[ProcessingJob, DocumentFile]:
        with SessionLocal() as session:
            row = session.execute(
                select(ProcessingJob, DocumentFile)
                .join(DocumentFile, DocumentFile.document_id == ProcessingJob.document_id)
                .where(ProcessingJob.id == job_id)
            ).one_or_none()
            if row is None:
                raise ValueError("missing_original")
            job, file_record = row
            session.expunge(job)
            session.expunge(file_record)
            return job, file_record

    def _stage(self, job_id: str, state: str, increment_model: bool = False) -> None:
        with SessionLocal.begin() as session:
            job = session.execute(select(ProcessingJob).where(ProcessingJob.id == job_id).with_for_update()).scalar_one()
            if job.cancel_requested or job.state == "cancelled":
                raise ValueError("cancelled")
            job.state = state
            intermediate = dict(job.intermediate_json or {})
            stage_timestamps = dict(intermediate.get("stage_timestamps", {}))
            stage_timestamps[state] = _utcnow().isoformat()
            intermediate["stage_timestamps"] = stage_timestamps
            job.intermediate_json = intermediate
            if increment_model:
                job.model_call_attempts += 1
            document = session.get(Document, job.document_id)
            if document:
                document.processing_status = state
        logger.info("processing.stage", extra={"job_id": job_id, "state": state})

    def _ensure_not_cancelled(self, job_id: str) -> None:
        with SessionLocal() as session:
            job = session.get(ProcessingJob, job_id)
            if job is None or job.cancel_requested or job.state == "cancelled":
                raise ValueError("cancelled")
            document = session.get(Document, job.document_id)
            membership = session.get(OrganizationMembership, (job.organization_id, job.uploader_user_id))
            if (
                document is None
                or document.organization_id != job.organization_id
                or membership is None
                or membership.status != "active"
            ):
                raise ValueError("cancelled")

    def _save_intermediate(self, job_id: str, extraction: DocumentExtraction, duration_ms: int) -> None:
        with SessionLocal.begin() as session:
            job = session.get(ProcessingJob, job_id)
            if job:
                intermediate = dict(job.intermediate_json or {})
                intermediate.update({"extraction": extraction.model_dump(mode="json"), "model_duration_ms": duration_ms})
                job.intermediate_json = intermediate
                usage = getattr(self.ingestion.extraction_service, "last_usage", {})
                job.model_input_tokens = usage.get("input_tokens")
                job.model_output_tokens = usage.get("output_tokens")

    def _publish(
        self, job_id: str, attempt_id: str, title: str, content: str,
        extraction: DocumentExtraction, verified: bool, chunks: list[str], embeddings,
        document_embedding: list[float], final_state: str, duration_ms: int,
    ) -> None:
        with SessionLocal.begin() as session:
            job = session.execute(select(ProcessingJob).where(ProcessingJob.id == job_id).with_for_update()).scalar_one()
            if job.cancel_requested or job.state == "cancelled":
                raise ValueError("cancelled")
            document = session.get(Document, job.document_id)
            if document is None:
                raise ValueError("deleted")
            file_record = session.get(DocumentFile, document.id)
            session.execute(delete(DocumentChunk).where(DocumentChunk.document_id == document.id))
            session.execute(delete(DocumentIntelligence).where(DocumentIntelligence.document_id == document.id))
            document.title = title
            document.category = extraction.document_type
            document.content = content
            document.embedding_model = self.ingestion.embedding_service.model_name
            document.embedding = document_embedding
            document.processing_status = final_state
            document.review_status = "verified" if verified else "needs_review"
            document.processing_revision = job.processing_revision
            document.metadata_json = {**(document.metadata_json or {}), "original_available": True, "legacy_without_original": False}
            session.add(DocumentIntelligence(
                document_id=document.id,
                filename=file_record.original_filename if file_record else title,
                document_type=extraction.document_type,
                extracted_data=extraction.model_dump(mode="json"),
                evidence_verified=verified,
            ))
            for index, (chunk, embedding) in enumerate(zip(chunks, embeddings, strict=True)):
                session.add(DocumentChunk(
                    id=f"{document.id}:{index}", document_id=document.id, chunk_index=index,
                    content=chunk, embedding_model=self.ingestion.embedding_service.model_name,
                    embedding=embedding.tolist(),
                ))
            job.state = final_state
            job.processing_duration_ms = duration_ms
            job.completed_at = func.now()
            intermediate = dict(job.intermediate_json or {})
            stage_timestamps = dict(intermediate.get("stage_timestamps", {}))
            stage_timestamps[final_state] = _utcnow().isoformat()
            intermediate["stage_timestamps"] = stage_timestamps
            job.intermediate_json = intermediate
            attempt = session.get(ProcessingJobAttempt, attempt_id)
            if attempt:
                attempt.state = final_state
                attempt.duration_ms = duration_ms
                attempt.completed_at = func.now()

    def _can_retry(self, job_id: str, model_attempted: bool) -> bool:
        with SessionLocal() as session:
            job = session.get(ProcessingJob, job_id)
            return bool(job and job.attempt_count < job.max_attempts and (not model_attempted or job.intermediate_json.get("extraction")))

    def _fail(self, job_id: str, attempt_id: str, code: str, retryable: bool, duration_ms: int) -> None:
        with SessionLocal.begin() as session:
            job = session.get(ProcessingJob, job_id)
            if job is None:
                return
            state = "queued" if retryable else ("cancelled" if code == "cancelled" else "failed")
            job.state = state
            job.failure_code = code
            job.failure_message = _safe_failure(code)
            job.processing_duration_ms = duration_ms
            if not retryable:
                job.completed_at = func.now()
            document = session.get(Document, job.document_id)
            if document:
                document.processing_status = state
            attempt = session.get(ProcessingJobAttempt, attempt_id)
            if attempt:
                attempt.state = state
                attempt.failure_code = code
                attempt.failure_message = _safe_failure(code)
                attempt.duration_ms = duration_ms
                attempt.completed_at = func.now()

    def _cleanup_cancelled_original(self, job_id: str) -> None:
        object_key = None
        with SessionLocal.begin() as session:
            job = session.get(ProcessingJob, job_id)
            if job is None:
                return
            file_record = session.get(DocumentFile, job.document_id)
            if file_record:
                object_key = file_record.object_key
                session.delete(file_record)
            document = session.get(Document, job.document_id)
            if document:
                document.metadata_json = {**(document.metadata_json or {}), "original_available": False}
        if object_key:
            try:
                self.storage.delete(object_key)
            except StorageError:
                logger.error("Cancelled processing left a private orphan object", extra={"job_id": job_id})


def dispatch_outbox_batch(limit: int = 20) -> int:
    from app.worker.celery_app import celery_app

    published = 0
    now = _utcnow()
    with SessionLocal.begin() as session:
        rows = session.execute(
            select(TaskOutbox)
            .where(
                TaskOutbox.published_at.is_(None),
                or_(TaskOutbox.next_attempt_at.is_(None), TaskOutbox.next_attempt_at <= now),
            )
            .order_by(TaskOutbox.created_at)
            .limit(limit)
            .with_for_update(skip_locked=True)
        ).scalars().all()
        for event in rows:
            job = session.get(ProcessingJob, event.job_id)
            if job is None or job.state == "cancelled":
                event.published_at = func.now()
                continue
            task_id = str(uuid4())
            try:
                celery_app.send_task("bluknowledge.process_document", args=[job.id], task_id=task_id, queue="documents")
                event.published_at = func.now()
                event.last_error = None
                job.state = "queued"
                job.celery_task_id = task_id
                job.enqueued_at = func.now()
                intermediate = dict(job.intermediate_json or {})
                stage_timestamps = dict(intermediate.get("stage_timestamps", {}))
                stage_timestamps["queued"] = _utcnow().isoformat()
                intermediate["stage_timestamps"] = stage_timestamps
                job.intermediate_json = intermediate
                document = session.get(Document, job.document_id)
                if document:
                    document.processing_status = "queued"
                published += 1
            except Exception:
                event.publish_attempts += 1
                event.last_error = "Broker publication failed"
                event.next_attempt_at = now + timedelta(seconds=min(60, 2 ** min(event.publish_attempts, 5)))
                logger.warning("Outbox publication failed", extra={"outbox_id": event.id, "job_id": event.job_id})
    return published


def recover_stale_jobs() -> int:
    stale_before = _utcnow() - timedelta(seconds=int(os.getenv("PROCESSING_STALE_SECONDS", "1800")))
    recovered = 0
    with SessionLocal.begin() as session:
        jobs = session.execute(
            select(ProcessingJob)
            .where(ProcessingJob.state.in_(ACTIVE_STATES), ProcessingJob.updated_at < stale_before)
            .with_for_update(skip_locked=True)
        ).scalars().all()
        for job in jobs:
            job.state = "failed"
            job.failure_code = "worker_lost"
            job.failure_message = _safe_failure("worker_lost")
            job.completed_at = func.now()
            document = session.get(Document, job.document_id)
            if document:
                document.processing_status = "failed"
            recovered += 1
    return recovered
