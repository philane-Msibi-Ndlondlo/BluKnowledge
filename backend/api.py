from contextlib import asynccontextmanager

from fastapi import FastAPI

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

@asynccontextmanager
async def lifespan(app: FastAPI):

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

    yield


app = FastAPI(
    title="BluKnowledge API",
    version="1.0.0",
    lifespan=lifespan
)

app.include_router(router, prefix="/api")