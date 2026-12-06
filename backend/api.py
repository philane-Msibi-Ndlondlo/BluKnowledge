from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api.routes import router

from app.embeddings.local_embeddings import (
    LocalEmbeddingService
)

from app.retrieval.vector_search import (
    VectorSearchEngine
)


@asynccontextmanager
async def lifespan(app: FastAPI):

    service = LocalEmbeddingService()

    app.state.search_engine = VectorSearchEngine(
        service
    )

    yield


app = FastAPI(
    title="BluKnowledge API",
    version="1.0.0",
    lifespan=lifespan
)

app.include_router(router, prefix="/api")