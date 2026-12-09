from typing import Literal

from pydantic import BaseModel


class ExtractedField(BaseModel):

    name: str
    value: str
    evidence: str


class DocumentExtraction(BaseModel):

    document_type: Literal[
        "invoice",
        "contract",
        "quotation",
        "receipt",
        "policy",
        "other"
    ]

    title: str | None

    summary: str

    classification_evidence: str

    fields: list[ExtractedField]