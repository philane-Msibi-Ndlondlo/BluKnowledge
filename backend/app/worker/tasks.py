from __future__ import annotations

from celery.exceptions import SoftTimeLimitExceeded

from app.documents.ingestion_service import DocumentIngestionService
from app.documents.processing import DocumentProcessor, RetryableProcessingError
from app.embeddings.local_embeddings import LocalEmbeddingService
from app.storage import get_object_storage
from app.worker.celery_app import celery_app

_processor: DocumentProcessor | None = None


def get_processor() -> DocumentProcessor:
    global _processor
    if _processor is None:
        embedding_service = LocalEmbeddingService()
        _processor = DocumentProcessor(
            get_object_storage(),
            DocumentIngestionService(embedding_service),
        )
    return _processor


@celery_app.task(bind=True, name="bluknowledge.process_document", max_retries=2)
def process_document(self, job_id: str):
    try:
        return get_processor().process(job_id, self.request.id)
    except RetryableProcessingError as exc:
        raise self.retry(exc=exc, countdown=min(60, 5 * (2 ** self.request.retries)))
    except SoftTimeLimitExceeded:
        # The stale-job recovery loop converts the durable database state to a
        # safe failure if this worker cannot finish its cleanup before exit.
        raise


@celery_app.task(name="bluknowledge.health")
def health() -> dict:
    return {"status": "healthy"}
