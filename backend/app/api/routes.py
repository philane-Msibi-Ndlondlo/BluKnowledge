from time import perf_counter

from fastapi import APIRouter, Request

from app.api.schemas import (
    SearchRequest,
    SearchResponse,
    AskRequest,
    AskResponse
)

router = APIRouter()


@router.get("/health")
def health():
    return {"status": "healthy"}


@router.post("/search", response_model=SearchResponse)
def search(body: SearchRequest, request: Request):

    engine = request.app.state.search_engine

    start = perf_counter()

    results = engine.search(
        query=body.query,
        k=body.k,
        category=body.category
    )

    return SearchResponse(
        query=body.query,
        results=results,
        duration=round(perf_counter() - start, 4)
    )

@router.post("/ask", response_model=AskResponse)
def ask(body: AskRequest, request: Request):

    rag_service = request.app.state.rag_service

    start = perf_counter()

    result = rag_service.ask(
        question=body.question,
        k=body.k
    )

    return AskResponse(
        **result,
        duration=round(perf_counter() - start, 4)
    )