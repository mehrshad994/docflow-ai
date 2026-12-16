"""Image preprocessing applied before OCR."""

from io import BytesIO

from core.logging import get_logger

logger = get_logger(__name__)


def preprocess_for_ocr(image_bytes: bytes) -> bytes:
    """Improve OCR accuracy: grayscale + autocontrast.

    Deskew and denoising are intentionally left to Tesseract's own defaults in
    the MVP; adding them without a measurable accuracy gain would only add a
    Pillow dependency surface and CPU cost.
    """
    try:
        from PIL import Image, ImageOps

        with Image.open(BytesIO(image_bytes)) as image:
            gray = ImageOps.grayscale(image)
            enhanced = ImageOps.autocontrast(gray)
            output = BytesIO()
            enhanced.save(output, format="PNG")
            return output.getvalue()
    except Exception as exc:  # noqa: BLE001 - preprocessing must never break the job
        logger.warning("Image preprocessing failed, using the original: %s", exc)
        return image_bytes


__all__ = ["preprocess_for_ocr"]
