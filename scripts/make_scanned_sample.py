"""Regenerate docs/samples/scanned-invoice.pdf.

The sample is an *image-only* PDF (a rendered picture of the invoice with no
text layer), which is exactly what a flatbed scan produces — it is the fixture
that exercises the OCR path end to end.

Usage:  python -m scripts.make_scanned_sample
"""

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from tests.pdf_builder import INVOICE_TEXT

OUTPUT = Path("docs/samples/scanned-invoice.pdf")


def render(lines: list[str]) -> Image.Image:
    width, height = 1275, 1650  # A4 at 150 dpi
    image = Image.new("RGB", (width, height), "white")
    draw = ImageDraw.Draw(image)
    font_path = Path("C:/Windows/Fonts/arial.ttf")
    font = ImageFont.truetype(str(font_path), 28) if font_path.exists() else ImageFont.load_default()
    y = 140
    for line in lines:
        draw.text((110, y), line, fill=(20, 20, 20), font=font)
        y += 46
    return image


def main() -> None:
    # A distinct invoice number keeps the scanned sample from tripping the
    # duplicate detector against docs/samples/demo-invoice.pdf (same layout,
    # different document).
    text = INVOICE_TEXT.replace("INV-2026-001", "INV-2026-SCAN1")
    lines = [line for line in text.splitlines() if line.strip()]
    image = render(lines)
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    image.save(OUTPUT, "PDF", resolution=150)
    print(f"wrote {OUTPUT} ({OUTPUT.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
