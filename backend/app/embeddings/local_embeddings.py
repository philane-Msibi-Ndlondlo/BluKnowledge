import os
import numpy as np

from dotenv import load_dotenv
from sentence_transformers import SentenceTransformer

load_dotenv()


class LocalEmbeddingService:

    def __init__(self):

        self.model_name = os.environ[
            "LOCAL_EMBEDDING_MODEL"
        ]

        self.model = SentenceTransformer(
            self.model_name
        )

    def embed(self, text: str) -> np.ndarray:

        if not text.strip():
            raise ValueError("Text cannot be empty")

        return self.model.encode(
            text,
            normalize_embeddings=True,
            convert_to_numpy=True
        )

    def embed_batch(self, texts: list[str]) -> list[np.ndarray]:

        if not texts:
            return []

        if any(not text.strip() for text in texts):
            raise ValueError("Text cannot be empty")

        response = self.model.encode(
            texts,
            batch_size=32,
            normalize_embeddings=True,
            convert_to_numpy=True
        )

        return list(response)