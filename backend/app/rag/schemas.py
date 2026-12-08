from pydantic import BaseModel


class Citation(BaseModel):
    source_id: str
    quote: str


class Claim(BaseModel):
    text: str
    citations: list[Citation]


class RAGOutput(BaseModel):
    claims: list[Claim]