"""OCR engine adapter.

``pytesseract`` and the Tesseract binary are optional: the package is only
imported when OCR is actually needed, so a machine without Tesseract can still
run the whole digital-PDF flow. When OCR is unavailable the caller receives a
typed error instead of silently returning empty text.
"""

import os
from dataclasses import dataclass
from io import BytesIO

from core.logging import get_logger

logger = get_logger(__name__)


class OCREngineUnavailable(RuntimeError):
    """No OCR backend could be loaded on this machine."""


@dataclass
class OCRResult:
    text: str
    engine: str
    confidence: float | None = None


def _load_tesseract():
    try:
        import pytesseract  # type: ignore[import-not-found]
        from PIL import Image  # noqa: F401 - import order matters for pytesseract

        # Windows installers often leave Tesseract off PATH; an explicit
        # binary path (settings/env) wins over the PATH lookup.
        from core.config import get_settings  # local import: avoids import cycles

        explicit = (get_settings().tesseract_cmd or os.environ.get("TESSERACT_CMD", "")).strip()
        if explicit:
            pytesseract.pytesseract.tesseract_cmd = explicit

        # Raises if the binary itself is missing.
        pytesseract.get_tesseract_version()
    except Exception as exc:  # noqa: BLE001 - any failure means "unavailable"
        raise OCREngineUnavailable(
            "Tesseract OCR is not installed. Install tesseract-ocr and "
            "``pip install pytesseract`` to process scanned documents."
        ) from exc
    return pytesseract


def run_ocr(image_bytes: bytes, *, language: str = "eng") -> OCRResult:
    """OCR a single PNG/JPEG image."""
    from PIL import Image

    engine = _load_tesseract()
    with Image.open(BytesIO(image_bytes)) as image:
        if image.mode not in ("RGB", "L"):
            image = image.convert("RGB")
        text = engine.image_to_string(image, lang=language)
    return OCRResult(text=text.strip(), engine=f"tesseract:{language}")


__all__ = ["OCRResult", "OCREngineUnavailable", "run_ocr"]
