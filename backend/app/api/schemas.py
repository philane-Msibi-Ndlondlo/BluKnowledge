from pydantic import BaseModel, Field, ConfigDict


class SearchRequest(BaseModel):

    model_config = ConfigDict(
        str_strip_whitespace=True,
        extra="forbid"
    )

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