"""PDF / image text extraction.

Digital PDFs are read directly with pypdf; only documents that contain no
extractable text are sent to the OCR engine (never both).
"""

from dataclasses import dataclass
from io import BytesIO

from pypdf import PdfReader

from core.logging import get_logger

logger = get_logger(__name__)

# A page with fewer characters than this is considered "no real text layer".
MIN_TEXT_CHARS_PER_PAGE = 12


@dataclass
class PageText:
    page_number: int
    text: str
    method: str  # "pdf_text" | "ocr"


@dataclass
class ParsedDocument:
    pages: list[PageText]
    needs_ocr: bool
    # Embedded page images, used as OCR input for scanned PDFs: (page, png/jpeg bytes)
    page_images: list[tuple[int, bytes]] | None = None

    @property
    def text(self) -> str:
        return "\n\n".join(page.text for page in self.pages)

    @property
    def page_count(self) -> int:
        return len(self.pages)


def extract_page_images(reader: PdfReader, *, limit: int = 20) -> list[tuple[int, bytes]]:
    """Pull embedded rasters out of a scanned PDF (no poppler/pdf2image needed)."""
    images: list[tuple[int, bytes]] = []
    for index, page in enumerate(reader.pages, start=1):
        if len(images) >= limit:
            break
        try:
            for image in page.images:
                data = image.data
                if data:
                    images.append((index, data))
                    break  # one image per page is enough for a scan
        except Exception as exc:  # noqa: BLE001 - malformed scans are common
            logger.warning("Could not read images of page %s: %s", index, exc)
    return images


def parse_pdf(data: bytes) -> ParsedDocument:
    """Extract the text layer of a PDF and decide whether OCR is required."""
    reader = PdfReader(BytesIO(data))
    pages: list[PageText] = []
    textful = 0

    for index, page in enumerate(reader.pages, start=1):
        try:
            text = (page.extract_text() or "").strip()
        except Exception as exc:  # noqa: BLE001 - a broken page must not kill the job
            logger.warning("pypdf failed on page %s: %s", index, exc)
            text = ""
        if len(text) >= MIN_TEXT_CHARS_PER_PAGE:
            textful += 1
        pages.append(PageText(page_number=index, text=text, method="pdf_text"))

    needs_ocr = not pages or textful == 0
    images = extract_page_images(reader) if needs_ocr else []
    return ParsedDocument(pages=pages, needs_ocr=needs_ocr, page_images=images)


def parse_image(data: bytes) -> ParsedDocument:
    """Images always require OCR."""
    return ParsedDocument(
        pages=[PageText(page_number=1, text="", method="ocr")],
        needs_ocr=True,
    )


def parse_bytes(data: bytes, mime_type: str) -> ParsedDocument:
    if mime_type == "application/pdf":
        return parse_pdf(data)
    if mime_type in {"image/png", "image/jpeg"}:
        return parse_image(data)
    raise ValueError(f"Unsupported mime type '{mime_type}'.")


__all__ = ["MIN_TEXT_CHARS_PER_PAGE", "PageText", "ParsedDocument", "parse_bytes", "parse_pdf"]
