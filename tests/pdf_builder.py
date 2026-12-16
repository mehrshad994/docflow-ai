"""Minimal but valid single-page PDF writer used to build test fixtures.

Written by hand so the test suite needs no PDF generation dependency, and with
a correct cross-reference table so ``pypdf`` reads it without repairing.
"""

from __future__ import annotations


def build_pdf(lines: list[str]) -> bytes:
    """Return a one-page Helvetica PDF containing ``lines`` of text."""
    if isinstance(lines, str):  # convenience: allow a single block of text
        lines = lines.splitlines()

    content_parts = ["BT", "/F1 11 Tf", "14 TL", "54 740 Td"]
    for index, line in enumerate(lines):
        if index:
            content_parts.append("T*")
        content_parts.append(f"({_escape(line)}) Tj")
    content_parts.append("ET")
    stream = "\n".join(content_parts).encode("latin-1", errors="replace")

    objects: dict[int, bytes] = {
        1: b"<< /Type /Catalog /Pages 2 0 R >>",
        2: b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        3: (
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            b"/Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>"
        ),
        4: b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream",
        5: b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    }

    out = bytearray(b"%PDF-1.4\n")
    offsets: dict[int, int] = {}
    for number in sorted(objects):
        offsets[number] = len(out)
        out += f"{number} 0 obj\n".encode()
        out += objects[number]
        out += b"\nendobj\n"

    xref_offset = len(out)
    count = len(objects) + 1
    out += f"xref\n0 {count}\n".encode()
    out += b"0000000000 65535 f \n"
    for number in sorted(objects):
        out += f"{offsets[number]:010d} 00000 n \n".encode()

    out += (
        f"trailer\n<< /Size {count} /Root 1 0 R >>\n"
        f"startxref\n{xref_offset}\n%%EOF\n"
    ).encode()
    return bytes(out)


def _escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


INVOICE_TEXT = """\
INVOICE
Invoice Number: INV-2026-001
Invoice Date: 2026-12-10
Due Date: 2027-01-10
Currency: EUR
Supplier: Example Supplier GmbH
Tax ID: DE123456789
Subtotal: 1000.00
Discount: 50.00
Tax Rate: 19.00
Tax Amount: 180.50
Total: 1130.50
Description Quantity Unit Price Line Total
Laptop 2 500.00 1000.00
"""


def invoice_pdf() -> bytes:
    return build_pdf(INVOICE_TEXT)


__all__ = ["INVOICE_TEXT", "build_pdf", "invoice_pdf"]
