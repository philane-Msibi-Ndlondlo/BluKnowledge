import asyncio
import logging
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app.api.routes import router

from app.embeddings.local_embeddings import (
    LocalEmbeddingService
)

from app.retrieval.vector_search import (
    VectorSearchEngine
)

from app.retrieval.chunk_search import ChunkSearchEngine
from app.retrieval.reranker import DocumentReranker
from app.retrieval.hybrid_search import HybridSearchEngine
from app.rag.rag_service import RAGService
from app.conversations import ConversationService
from app.documents.processing import AsyncUploadService, dispatch_outbox_batch, recover_stale_jobs
from app.storage import get_object_storage
from app.runtime import comma_separated, validate_production_environment
from app.security.http import RequestBodyLimitMiddleware, SecurityHeadersMiddleware


async def _outbox_loop() -> None:
    while True:
        try:
            await asyncio.to_thread(dispatch_outbox_batch)
            await asyncio.to_thread(recover_stale_jobs)
        except Exception:
            # Individual publication errors are persisted on the outbox row.
            # This guard keeps a transient database or broker failure from
            # terminating the API's dispatcher loop.
            pass
        await asyncio.sleep(2)

@asynccontextmanager
async def lifespan(app: FastAPI):

    validate_production_environment()

    embedding_service = LocalEmbeddingService()

    app.state.search_engine = VectorSearchEngine(
        embedding_service
    )

    chunk_search = ChunkSearchEngine(
        embedding_service
    )

    reranker = DocumentReranker()

    hybrid_search = HybridSearchEngine(
        chunk_search,
        reranker
    )

    app.state.rag_service = RAGService(
        hybrid_search
    )
    app.state.conversation_service = ConversationService(app.state.rag_service)

    app.state.object_storage = get_object_storage()
    app.state.upload_service = AsyncUploadService(app.state.object_storage)
    outbox_task = (
        asyncio.create_task(_outbox_loop())
        if os.getenv("OUTBOX_DISPATCH_MODE", "inline").lower() == "inline"
        else None
    )

    try:
        yield
    finally:
        if outbox_task is not None:
            outbox_task.cancel()
            try:
                await outbox_task
            except asyncio.CancelledError:
                pass


app = FastAPI(
    title="BluKnowledge API",
    version="1.0.0",
    lifespan=lifespan
)

app.add_middleware(RequestBodyLimitMiddleware)
app.add_middleware(SecurityHeadersMiddleware)
trusted_hosts = comma_separated("TRUSTED_HOSTS", "localhost,127.0.0.1,testserver")
app.add_middleware(TrustedHostMiddleware, allowed_hosts=trusted_hosts)
cors_origins = comma_separated("CORS_ALLOWED_ORIGINS")
if cors_origins:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "Idempotency-Key", "X-Request-ID"],
    )


@app.exception_handler(Exception)
async def unhandled_exception(request: Request, exc: Exception):
    logging.getLogger("uvicorn.error").exception(
        "Unhandled request failure",
        extra={"path": request.url.path, "failure_type": type(exc).__name__},
    )
    return JSONResponse(status_code=500, content={"detail": "The request could not be completed"})

app.include_router(router, prefix="/api")
