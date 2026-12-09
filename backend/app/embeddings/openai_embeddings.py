import os
import numpy as np

from dotenv import load_dotenv

from app.ai import create_openai_client
load_dotenv()


class OpenAIEmbeddingService:

    def __init__(self):

        self.client = create_openai_client()

        self.model = os.environ["OPENAI_EMBEDDING_MODEL"]

    def embed(self, text: str) -> np.ndarray:

        if not text.strip():
            raise ValueError("Text cannot be empty")

        response = self.client.embeddings.create(
            model=self.model,
            input=text
        )

        return np.array(
            response.data[0].embedding,
            dtype=np.float32
        )

    def embed_batch(self, texts: list[str]) -> list[np.ndarray]:

        if not texts:
            return []

        if any(not text.strip() for text in texts):
            raise ValueError("Text cannot be empty")

        response = self.client.embeddings.create(
            model=self.model,
            input=texts
        )

        return [
            np.array(item.embedding, dtype=np.float32)
            for item in sorted(
                response.data,
                key=lambda item: item.index
            )
        ]
