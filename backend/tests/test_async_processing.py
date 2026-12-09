from __future__ import annotations

from pathlib import Path
import numpy as np
import pytest
from fastapi import HTTPException
from sqlalchemy import func, select

from app.database.models import Document, DocumentChunk, DocumentIntelligence, OrganizationMembership, ProcessingJob, TaskOutbox
from app.documents.file_validation import FileValidationError, validate_upload
from app.documents.ingestion_service import DocumentIngestionService
from app.documents.processing import AsyncUploadService, DocumentProcessor, ProcessingJobService, RetryableProcessingError, dispatch_outbox_batch, recover_stale_jobs
from app.documents.service import DocumentService
from app.extraction.schemas import DocumentExtraction, ExtractedField
from app.retrieval.chunk_search import ChunkSearchEngine
from app.security.context import AppRole, AuthContext
from app.storage.service import LocalObjectStorage, StorageError


def context(user: str, role: AppRole) -> AuthContext:
    return AuthContext(user_id=user, organization_id="org_a", role=role)


class OfflineEmbeddings:
    model_name = "test-model"

    def embed(self, _text: str):
        return np.array([1.0] + [0.0] * 383)

    def embed_batch(self, texts: list[str]):
        return [np.array([1.0] + [0.0] * 383) for _ in texts]


class OfflineExtraction:
    calls = 0

    def extract(self, content: str) -> DocumentExtraction:
        self.calls += 1
        evidence = "The total fixed project fee is ZAR 38,000.00."
        assert evidence in content
        return DocumentExtraction(
            document_type="contract",
            title="Phase 4.3 Offline Agreement",
            summary="A synthetic client service agreement.",
            classification_evidence=evidence,
            fields=[ExtractedField(name="agreement_value", value="ZAR 38,000.00", evidence=evidence)],
        )

    @staticmethod
    def validate_evidence(extraction: DocumentExtraction, content: str) -> bool:
        return extraction.classification_evidence in content and all(field.evidence in content for field in extraction.fields)


def agreement_upload():
    path = Path(__file__).parents[1] / "data" / "sample_documents" / "agreement.pdf"
    return validate_upload("phase-4-3-agreement.pdf", path.read_bytes(), "application/pdf")


def test_upload_validation_checks_signature_package_size_and_checksum(monkeypatch):
    upload = agreement_upload()
    assert upload.checksum_sha256 and len(upload.checksum_sha256) == 64
    assert upload.filename == "phase-4-3-agreement.pdf"
    with pytest.raises(FileValidationError) as mismatch:
        validate_upload("fake.pdf", b"not a pdf", "application/pdf")
    assert mismatch.value.code == "content_mismatch"
    monkeypatch.setenv("MAX_UPLOAD_BYTES", "4")
    with pytest.raises(FileValidationError) as too_large:
        validate_upload("small.pdf", b"%PDF-more", "application/pdf")
    assert too_large.value.code == "file_too_large"


def test_phase43_openapi_contract_exposes_async_jobs_and_downloads():
    from api import app

    schema = app.openapi()
    paths = schema["paths"]
    assert "202" in paths["/api/documents/upload"]["post"]["responses"]
    assert {"get"} <= set(paths["/api/processing/jobs"])
    assert {"get"} <= set(paths["/api/processing/jobs/{job_id}"])
    assert {"post"} <= set(paths["/api/processing/jobs/{job_id}/retry"])
    assert {"post"} <= set(paths["/api/processing/jobs/{job_id}/cancel"])
    assert {"get"} <= set(paths["/api/documents/{document_id}/download"])


def test_local_storage_is_private_scoped_and_cleans_up(tmp_path):
    storage = LocalObjectStorage(tmp_path / "private")
    key = "organizations/abc/documents/id/original.pdf"
    storage.put_bytes(key, b"%PDF-test", "application/pdf")
    assert storage.read_bytes(key) == b"%PDF-test"
    assert (tmp_path / "private" / key).stat().st_mode & 0o777 == 0o600
    storage.delete(key)
    assert not (tmp_path / "private" / key).exists()
    with pytest.raises(Exception):
        storage.put_bytes("../escape.pdf", b"x", "application/pdf")


def test_offline_upload_worker_search_idempotency_and_authorization(seeded_workspace, tmp_path):
    storage = LocalObjectStorage(tmp_path / "objects")
    upload_service = AsyncUploadService(storage)
    admin = context("admin", AppRole.ADMINISTRATOR)
    accepted = upload_service.create_upload(agreement_upload(), admin, "restricted", "offline-e2e-key")
    duplicate = upload_service.create_upload(agreement_upload(), admin, "restricted", "offline-e2e-key")
    assert accepted["duplicate"] is False
    assert duplicate == {**accepted, "duplicate": True}

    extraction = OfflineExtraction()
    processor = DocumentProcessor(storage, DocumentIngestionService(OfflineEmbeddings(), extraction_service=extraction))
    result = processor.process(accepted["job_id"], "offline-worker-1")
    repeated = processor.process(accepted["job_id"], "offline-worker-duplicate-delivery")
    assert result["status"] == "ready"
    assert repeated["status"] == "ignored"
    assert extraction.calls == 1

    with seeded_workspace() as session:
        document = session.get(Document, accepted["document_id"])
        job = session.get(ProcessingJob, accepted["job_id"])
        assert document.processing_status == "ready"
        assert job.state == "ready" and job.attempt_count == 1 and job.model_call_attempts == 1
        assert {"uploaded", "parsing", "extracting", "embedding", "indexing", "ready"} <= set(job.intermediate_json["stage_timestamps"])
        assert session.scalar(select(func.count(DocumentChunk.id)).where(DocumentChunk.document_id == document.id)) > 0
        assert session.get(DocumentIntelligence, document.id).evidence_verified is True

    keyword = ChunkSearchEngine(OfflineEmbeddings()).keyword_search("fixed project fee", context=admin, k=20)
    assert accepted["document_id"] in {item["document_id"] for item in keyword}

    viewer = context("viewer", AppRole.VIEWER)
    with pytest.raises(HTTPException) as hidden_document:
        DocumentService().get_text(viewer, accepted["document_id"])
    with pytest.raises(HTTPException) as hidden_file:
        DocumentService().get_original_file(viewer, accepted["document_id"])
    with pytest.raises(HTTPException) as hidden_job:
        ProcessingJobService().get_job(viewer, accepted["job_id"])
    assert hidden_document.value.status_code == hidden_file.value.status_code == hidden_job.value.status_code == 404
    assert accepted["document_id"] not in {item["document_id"] for item in ChunkSearchEngine(OfflineEmbeddings()).keyword_search("fixed project fee", context=viewer, k=20)}

    object_key = DocumentService().delete_document(admin, accepted["document_id"])
    storage.delete(object_key)
    assert not (storage.root / object_key).exists()
    with seeded_workspace() as session:
        assert session.get(Document, accepted["document_id"]) is None


def test_outbox_record_is_durable_until_broker_ack(seeded_workspace, tmp_path):
    storage = LocalObjectStorage(tmp_path / "objects")
    accepted = AsyncUploadService(storage).create_upload(agreement_upload(), context("admin", AppRole.ADMINISTRATOR), "restricted", "outbox-key")
    with seeded_workspace() as session:
        event = session.scalar(select(TaskOutbox).where(TaskOutbox.job_id == accepted["job_id"]))
        assert event is not None and event.published_at is None


def test_broker_outage_preserves_committed_job_until_recovery(seeded_workspace, tmp_path, monkeypatch):
    from app.worker.celery_app import celery_app

    storage = LocalObjectStorage(tmp_path / "objects")
    accepted = AsyncUploadService(storage).create_upload(
        agreement_upload(), context("admin", AppRole.ADMINISTRATOR), "restricted", "broker-recovery-key"
    )

    monkeypatch.setattr(celery_app, "send_task", lambda *_args, **_kwargs: (_ for _ in ()).throw(ConnectionError("offline")))
    assert dispatch_outbox_batch() == 0
    with seeded_workspace() as session:
        event = session.scalar(select(TaskOutbox).where(TaskOutbox.job_id == accepted["job_id"]))
        job = session.get(ProcessingJob, accepted["job_id"])
        assert event.published_at is None
        assert event.publish_attempts == 1
        assert event.last_error == "Broker publication failed"
        assert job.state == "uploaded"

    sent = []
    monkeypatch.setattr(celery_app, "send_task", lambda *args, **kwargs: sent.append((args, kwargs)))
    with seeded_workspace.begin() as session:
        event = session.scalar(select(TaskOutbox).where(TaskOutbox.job_id == accepted["job_id"]))
        event.next_attempt_at = None
    assert dispatch_outbox_batch() == 1
    assert sent and sent[0][0][0] == "bluknowledge.process_document"
    with seeded_workspace() as session:
        event = session.scalar(select(TaskOutbox).where(TaskOutbox.job_id == accepted["job_id"]))
        job = session.get(ProcessingJob, accepted["job_id"])
        assert event.published_at is not None
        assert job.state == "queued"


def test_pending_document_is_not_searchable_or_content_readable(seeded_workspace, tmp_path):
    storage = LocalObjectStorage(tmp_path / "objects")
    accepted = AsyncUploadService(storage).create_upload(agreement_upload(), context("admin", AppRole.ADMINISTRATOR), "organization", "pending-key")
    results = ChunkSearchEngine(OfflineEmbeddings()).keyword_search("project fee", context=context("admin", AppRole.ADMINISTRATOR), k=20)
    assert accepted["document_id"] not in {item["document_id"] for item in results}
    with pytest.raises(HTTPException) as error:
        DocumentService().get_text(context("admin", AppRole.ADMINISTRATOR), accepted["document_id"])
    assert error.value.status_code == 409


def test_different_owner_or_visibility_does_not_merge_uploads(seeded_workspace, tmp_path):
    storage = LocalObjectStorage(tmp_path / "objects")
    service = AsyncUploadService(storage)
    upload = agreement_upload()
    admin_restricted = service.create_upload(upload, context("admin", AppRole.ADMINISTRATOR), "restricted", None)
    admin_org = service.create_upload(upload, context("admin", AppRole.ADMINISTRATOR), "organization", None)
    member_restricted = service.create_upload(upload, context("member", AppRole.MEMBER), "restricted", None)
    assert len({admin_restricted["document_id"], admin_org["document_id"], member_restricted["document_id"]}) == 3


def test_worker_fails_safe_when_uploader_membership_is_deactivated(seeded_workspace, tmp_path):
    storage = LocalObjectStorage(tmp_path / "objects")
    admin = context("admin", AppRole.ADMINISTRATOR)
    accepted = AsyncUploadService(storage).create_upload(agreement_upload(), admin, "restricted", "inactive-member-key")
    with seeded_workspace.begin() as session:
        session.get(OrganizationMembership, ("org_a", "admin")).status = "inactive"
    extraction = OfflineExtraction()
    result = DocumentProcessor(storage, DocumentIngestionService(OfflineEmbeddings(), extraction_service=extraction)).process(
        accepted["job_id"], "offline-worker-inactive"
    )
    assert result["status"] == "cancelled"
    assert extraction.calls == 0
    with seeded_workspace() as session:
        job = session.get(ProcessingJob, accepted["job_id"])
        assert job.state == "cancelled"


def test_transient_storage_retries_are_bounded(seeded_workspace, tmp_path):
    class UnavailableStorage(LocalObjectStorage):
        def read_bytes(self, object_key: str) -> bytes:
            raise StorageError("offline test outage")

    storage = UnavailableStorage(tmp_path / "objects")
    accepted = AsyncUploadService(storage).create_upload(agreement_upload(), context("admin", AppRole.ADMINISTRATOR), "restricted", "retry-limit-key")
    processor = DocumentProcessor(storage, DocumentIngestionService(OfflineEmbeddings(), extraction_service=OfflineExtraction()))
    with pytest.raises(RetryableProcessingError):
        processor.process(accepted["job_id"], "retry-worker-1")
    with pytest.raises(RetryableProcessingError):
        processor.process(accepted["job_id"], "retry-worker-2")
    result = processor.process(accepted["job_id"], "retry-worker-3")
    assert result["status"] == "failed"
    with seeded_workspace() as session:
        job = session.get(ProcessingJob, accepted["job_id"])
        assert job.attempt_count == job.max_attempts == 3
        assert job.failure_code == "storage_unavailable"
        assert job.model_call_attempts == 0


def test_cancelled_or_deleted_job_cannot_recreate_document(seeded_workspace, tmp_path):
    storage = LocalObjectStorage(tmp_path / "objects")
    admin = context("admin", AppRole.ADMINISTRATOR)
    accepted = AsyncUploadService(storage).create_upload(agreement_upload(), admin, "restricted", "cancel-key")
    cancelled = ProcessingJobService().cancel(admin, accepted["job_id"])
    assert cancelled["state"] == "cancelled"
    object_key = ProcessingJobService().abandon_original(admin, accepted["job_id"])
    storage.delete(object_key)
    result = DocumentProcessor(storage, DocumentIngestionService(OfflineEmbeddings(), extraction_service=OfflineExtraction())).process(
        accepted["job_id"], "late-delivery"
    )
    assert result["status"] == "ignored"
    with seeded_workspace() as session:
        document = session.get(Document, accepted["document_id"])
        assert document.processing_status == "cancelled"
        assert session.scalar(select(func.count(DocumentChunk.id)).where(DocumentChunk.document_id == document.id)) == 0

    replacement = AsyncUploadService(storage).create_upload(agreement_upload(), admin, "restricted", "cancel-replacement-key")
    assert replacement["document_id"] != accepted["document_id"] and replacement["duplicate"] is False

    deleted = AsyncUploadService(storage).create_upload(agreement_upload(), admin, "restricted", "delete-key")
    key = DocumentService().delete_document(admin, deleted["document_id"])
    storage.delete(key)
    assert DocumentProcessor(storage, DocumentIngestionService(OfflineEmbeddings(), extraction_service=OfflineExtraction())).process(
        deleted["job_id"], "post-delete-delivery"
    )["status"] == "ignored"


def test_stale_worker_state_is_recovered_for_manual_retry(seeded_workspace, tmp_path):
    from datetime import datetime, timedelta, timezone

    storage = LocalObjectStorage(tmp_path / "objects")
    admin = context("admin", AppRole.ADMINISTRATOR)
    accepted = AsyncUploadService(storage).create_upload(agreement_upload(), admin, "restricted", "stale-key")
    with seeded_workspace.begin() as session:
        job = session.get(ProcessingJob, accepted["job_id"])
        job.state = "parsing"
        job.updated_at = datetime.now(timezone.utc) - timedelta(hours=2)
    assert recover_stale_jobs() == 1
    failed = ProcessingJobService().get_job(admin, accepted["job_id"])
    assert failed["state"] == "failed" and failed["failure_code"] == "worker_lost"
    retried = ProcessingJobService().retry(admin, accepted["job_id"])
    assert retried["state"] == "uploaded"
