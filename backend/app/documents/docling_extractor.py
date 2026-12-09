from pathlib import Path

from docling.datamodel.base_models import InputFormat

from docling.datamodel.pipeline_options import (
    PdfPipelineOptions,
    TesseractCliOcrOptions
)

from docling.document_converter import (
    DocumentConverter,
    PdfFormatOption
)


class DoclingExtractor:

    def __init__(self):

        options = PdfPipelineOptions()

        options.do_ocr = True
        options.do_table_structure = True

        options.ocr_options = TesseractCliOcrOptions(
            lang=["eng"]
        )

        self.converter = DocumentConverter(
            format_options={
                InputFormat.PDF: PdfFormatOption(
                    pipeline_options=options
                )
            }
        )

    def extract(self, path: Path) -> str:

        path = Path(path)

        if not path.is_file():
            raise FileNotFoundError(path)

        result = self.converter.convert(path)

        return result.document.export_to_markdown()