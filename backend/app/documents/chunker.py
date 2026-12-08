class DocumentChunker:

    def __init__(
        self,
        chunk_size: int = 100,
        overlap: int = 20
    ):

        if chunk_size <= 0:
            raise ValueError("Chunk size must be positive")

        if not 0 <= overlap < chunk_size:
            raise ValueError("Invalid chunk overlap")

        self.chunk_size = chunk_size
        self.overlap = overlap

    def split(self, text: str) -> list[str]:

        words = text.split()

        chunks = []

        step = self.chunk_size - self.overlap

        for start in range(0, len(words), step):

            end = start + self.chunk_size

            chunk = words[start:end]

            chunks.append(" ".join(chunk))

            if end >= len(words):
                break

        return chunks