from pathlib import Path

from pypdf import PdfReader
from docx import Document
from docx.text.paragraph import Paragraph
from openpyxl import load_workbook


class DocumentExtractor:

    def extract_pdf(self, path: Path) -> list[dict]:

        reader = PdfReader(path)

        pages = []

        for number, page in enumerate(
            reader.pages, start=1
        ):

            text = page.extract_text() or ""

            pages.append({
                "page": number,
                "content": text
            })

        return pages

    def extract_word(self, path: Path) -> list[dict]:

        document = Document(path)

        sections = []

        for index, block in enumerate(
                document.iter_inner_content(), start=1
        ):

            if isinstance(block, Paragraph):
                text = block.text
                block_type = "paragraph"

            else:
                text = "\n".join(
                    " | ".join(
                        cell.text for cell in row.cells
                    )
                    for row in block.rows
                )

                block_type = "table"

            if text.strip():
                sections.append({
                    "section": index,
                    "type": block_type,
                    "content": text
                })

        return sections

    def extract_excel(self, path: Path) -> list[dict]:

        workbook = load_workbook(
            path,
            read_only=True,
            data_only=True,
            keep_links=False
        )

        sheets = []

        try:

            for sheet in workbook.worksheets:

                rows = []

                for row in sheet.iter_rows(
                        values_only=True
                ):

                    values = [
                        str(cell) if cell is not None else ""
                        for cell in row
                    ]

                    if any(values):
                        rows.append(" | ".join(values))

                sheets.append({
                    "sheet": sheet.title,
                    "content": "\n".join(rows)
                })

            return sheets

        finally:
            workbook.close()

    def extract(self, path: Path) -> list[dict]:

        path = Path(path)

        if not path.is_file():
            raise FileNotFoundError(path)

        extension = path.suffix.lower()

        match extension:

            case ".pdf":
                return self.extract_pdf(path)

            case ".docx":
                return self.extract_word(path)

            case ".xlsx":
                return self.extract_excel(path)

            case _:
                raise ValueError(
                    f"Unsupported file type: {extension}"
                )