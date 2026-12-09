from __future__ import annotations

import os
from pathlib import Path
from time import monotonic, sleep
from types import SimpleNamespace

import numpy as np
import pytest
from celery.contrib.testing.worker import start_worker
from docx import Document as WordDocument
from fastapi import HTTPException
from sqlalchemy import delete

from app.conversations.analytics import AnalyticsService
from app.conversations.service import ConversationService, REDACTED_ANSWER
from app.database.models import DocumentAccessGrant, ProcessingJob
from app.documents.file_validation import validate_upload
from app.documents.ingestion_service import DocumentIngestionService
from app.documents.processing import AsyncUploadService, DocumentProcessor, ProcessingJobService, dispatch_outbox_batch
from app.documents.service import DocumentService
from app.extraction.schemas import DocumentExtraction
from app.rag.rag_service import RAGService
from app.rag.schemas import Citation, Claim, RAGOutput
from app.retrieval.chunk_search import ChunkSearchEngine
from app.security.context import AppRole, AuthContext
from app.storage.service import LocalObjectStorage


pytestmark = pytest.mark.skipif(os.getenv("RUN_REDIS_INTEGRATION") != "1", reason="Redis integration is opt-in")
EVIDENCE = "Verification code BLUE-QUEUE-4317 approves a resilience budget of ZAR 12,345.67."


class Embeddings:
    model_name = "test-model"

    def embed_batch(self, texts):
        return [np.array([1.0] + [0.0] * 383) for _ in texts]

    def embed(self, _text):
        return np.array([1.0] + [0.0] * 383)


class Extraction:
    def extract(self, content):
        assert EVIDENCE in content
        return DocumentExtraction(
            document_type="policy",
            title="Unique Redis Celery Verification Memorandum",
            summary="Unique offline broker verification memorandum.",
            classification_evidence=EVIDENCE,
            fields=[],
        )

    @staticmethod
    def validate_evidence(extraction, content):
        return extraction.classification_evidence in content


def test_real_redis_and_celery_deliver_job_to_offline_worker(seeded_workspace, tmp_path, monkeypatch):
    from app.worker import tasks
    from app.worker.celery_app import celery_app

    storage = LocalObjectStorage(tmp_path / "objects")
    tasks._processor = DocumentProcessor(storage, DocumentIngestionService(Embeddings(), extraction_service=Extraction()))
    monkeypatch.setattr(tasks, "_processor", tasks._processor)
    path = tmp_path / "blue-queue-4317.docx"
    synthetic = WordDocument()
    synthetic.add_heading("Phase 4.3 Unique Queue Verification", level=1)
    synthetic.add_paragraph(EVIDENCE)
    synthetic.add_paragraph("This synthetic memorandum exists only for the offline end-to-end acceptance test.")
    synthetic.save(path)
    upload = validate_upload(path.name, path.read_bytes(), "application/vnd.openxmlformats-officedocument.wordprocessingml.document")
    context = AuthContext(user_id="admin", organization_id="org_a", role=AppRole.ADMINISTRATOR)
    accepted = AsyncUploadService(storage).create_upload(upload, context, "restricted", "redis-celery-integration")

    with start_worker(celery_app, perform_ping_check=False, pool="solo", concurrency=1, queues=["documents"]):
        assert dispatch_outbox_batch() == 1
        deadline = monotonic() + 45
        state = "queued"
        while monotonic() < deadline:
            with seeded_workspace() as session:
                state = session.get(ProcessingJob, accepted["job_id"]).state
            if state in {"ready", "needs_review", "failed"}:
                break
            sleep(0.25)
    assert state == "ready"

    class Search:
        def search(self, query, context, k):
            return ChunkSearchEngine(Embeddings()).keyword_search(query, context=context, k=k)

    source_id = f"{accepted['document_id']}:0"
    output = RAGOutput(claims=[Claim(
        text="The resilience budget is ZAR 12,345.67.",
        citations=[Citation(source_id=source_id, quote=EVIDENCE)],
    )])
    responses = SimpleNamespace(parse=lambda **_kwargs: SimpleNamespace(status="completed", output_parsed=output, usage=None, output=[]))
    rag = RAGService(Search(), client=SimpleNamespace(responses=responses), model="offline-test")
    result = rag.ask("What budget is approved by BLUE-QUEUE-4317?", context=context, k=5)
    assert result["citations"] == [{"source_id": source_id, "quote": EVIDENCE}]
    assert {source["document_id"] for source in result["retrieved_sources"]} == {accepted["document_id"]}

    viewer = AuthContext(user_id="viewer", organization_id="org_a", role=AppRole.VIEWER)
    hidden = rag.ask("What budget is approved by BLUE-QUEUE-4317?", context=viewer, k=5)
    assert hidden["citations"] == [] and hidden["retrieved_sources"] == []
    for operation in (
        lambda: DocumentService().get_original_file(viewer, accepted["document_id"]),
        lambda: DocumentService().get_text(viewer, accepted["document_id"]),
        lambda: DocumentService().get_chunks(viewer, accepted["document_id"]),
        lambda: ProcessingJobService().get_job(viewer, accepted["job_id"]),
    ):
        with pytest.raises(HTTPException) as denied:
            operation()
        assert denied.value.status_code == 404

    with seeded_workspace.begin() as session:
        session.add(DocumentAccessGrant(
            document_id=accepted["document_id"], user_id="viewer", permission="view", granted_by_user_id="admin"
        ))

    conversations = ConversationService(rag)
    conversation = conversations.create(viewer, "Queue acceptance")
    first = conversations.ask(
        viewer, conversation["id"], "What budget is approved by BLUE-QUEUE-4317?", 5, "conversation-first"
    )
    assert first["citations"][0]["document_id"] == accepted["document_id"]
    follow_up = conversations.ask(
        viewer, conversation["id"], "What amount does that approve?", 5, "conversation-follow-up"
    )
    assert follow_up["rewrite_performed"] is True
    assert follow_up["citations"][0]["document_id"] == accepted["document_id"]

    restored = ConversationService(rag).get(viewer, conversation["id"])
    assert [message["role"] for message in restored["messages"]] == ["user", "assistant", "user", "assistant"]
    feedback = conversations.feedback(viewer, conversation["id"], follow_up["id"], "helpful", "Verified offline")
    assert feedback["category"] == "helpful"
    metrics = AnalyticsService().get(context)
    assert metrics["questions"] == 2 and metrics["feedback"]["helpful"] == 1

    with seeded_workspace.begin() as session:
        session.execute(delete(DocumentAccessGrant).where(
            DocumentAccessGrant.document_id == accepted["document_id"],
            DocumentAccessGrant.user_id == "viewer",
        ))
    revoked = conversations.get(viewer, conversation["id"])
    assistant_messages = [message for message in revoked["messages"] if message["role"] == "assistant"]
    assert all(message["redacted"] and message["content"] == REDACTED_ANSWER for message in assistant_messages)
    assert all(message["citations"] == [] for message in assistant_messages)

    object_key = DocumentService().delete_document(context, accepted["document_id"])
    storage.delete(object_key)
    assert not (storage.root / object_key).exists()
