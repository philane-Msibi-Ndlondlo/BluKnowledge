from langchain_text_splitters import (
    RecursiveCharacterTextSplitter
)


class RecursiveDocumentChunker:

    def __init__(
        self,
        chunk_size: int = 600,
        overlap: int = 100
    ):

        self.splitter = RecursiveCharacterTextSplitter(
            chunk_size=chunk_size,
            chunk_overlap=overlap,
            separators=["\n\n", "\n", " ", ""]
        )

    def split(self, text: str) -> list[str]:

        return self.splitter.split_text(text)