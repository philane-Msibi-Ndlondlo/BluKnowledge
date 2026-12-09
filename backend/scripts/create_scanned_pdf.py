from pathlib import Path

import pypdfium2 as pdfium


directory = (
    Path(__file__).resolve().parents[1]
    / "data"
    / "sample_documents"
)

pdf = pdfium.PdfDocument(
    directory / "agreement.pdf"
)

images = []

try:
    for page in pdf:

        bitmap = page.render(scale=3)

        images.append(
            bitmap.to_pil().convert("RGB")
        )

    images[0].save(
        directory / "scanned_agreement.pdf",
        save_all=True,
        append_images=images[1:]
    )

finally:
    pdf.close()

    for image in images:
        image.close()

print("Scanned PDF created successfully")