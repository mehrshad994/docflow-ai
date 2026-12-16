"""Deterministic offline provider.

It is used for local development without API keys and by the test suite, so
unit/integration tests never depend on the network. It reads simple
``Key: Value`` pairs out of the prompt, which is exactly what the synthetic
invoices used in the tests contain.
"""

import json
import re
from typing import Any, TypeVar

from pydantic import BaseModel

from ai.providers.base import AIProvider
from core.exceptions import ProviderError

T = TypeVar("T", bound=BaseModel)

_PAIR = re.compile(r"^\s*([A-Za-z][A-Za-z0-9 _/-]{0,60}):\s*(.+?)\s*$", re.MULTILINE)

_HEADER_ALIASES = {
    "invoice number": "invoice_number",
    "invoice no": "invoice_number",
    "invoice #:": "invoice_number",
    "invoice date": "issue_date",
    "date": "issue_date",
    "due date": "due_date",
    "payment due": "due_date",
    "currency": "currency",
    "subtotal": "subtotal",
    "sub total": "subtotal",
    "discount": "discount",
    "tax rate": "tax_rate",
    "vat rate": "tax_rate",
    "tax": "tax_amount",
    "tax amount": "tax_amount",
    "vat": "tax_amount",
    "total": "total",
    "grand total": "total",
    "supplier": "supplier_name",
    "vendor": "supplier_name",
    "seller": "supplier_name",
    "tax id": "supplier_tax_id",
    "vat number": "supplier_tax_id",
}

_NUMERIC = re.compile(r"^-?[\d,]+\.\d+$|^-?[\d,]+$")
_ITEM_LINE = re.compile(
    r"^\s*[-*]?\s*(?P<desc>[A-Za-z].*?)\s+(?P<qty>[\d.,]+)\s+(?P<price>[\d.,]+)"
    r"(?:\s+(?P<total>[\d.,]+))?\s*$",
    re.MULTILINE,
)


def _clean_number(raw: str) -> str:
    return raw.replace(",", "").strip()


def _pairs(text: str) -> dict[str, str]:
    found: dict[str, str] = {}
    for match in _PAIR.finditer(text):
        key = match.group(1).strip().lower().rstrip(":")
        value = match.group(2).strip()
        if key and value and key not in found:
            found[key] = value
    return found


class MockProvider(AIProvider):
    name = "mock"

    def __init__(self, *, model: str = "mock-1") -> None:
        self._model = model

    async def generate_structured(
        self,
        *,
        system: str,
        user: str,
        schema: type[T],
        model: str | None = None,
    ) -> T:
        payload = self._parse(user, schema.__name__)
        try:
            return schema.model_validate(payload)
        except Exception as exc:  # noqa: BLE001 - surfaced as a provider failure
            raise ProviderError(
                "Mock provider produced an invalid payload.",
                details={"error": str(exc), "payload": payload},
            ) from exc

    async def generate_text(self, *, system: str, user: str, model: str | None = None) -> str:
        return user[:2000]

    def _parse(self, user: str, schema_name: str) -> dict[str, Any]:
        if schema_name == "ClassificationResult":
            lowered = user.lower()
            label = "unknown"
            if "invoice" in lowered and "purchase order" not in lowered:
                label = "purchase_invoice"
            elif "purchase order" in lowered:
                label = "purchase_order"
            elif "receipt" in lowered:
                label = "receipt"
            return {
                "document_type": label,
                "confidence": 0.9 if label != "unknown" else 0.3,
                "reason": "Rule-based mock classification.",
            }

        if schema_name == "ExtractionResult":
            return {
                "invoice": self._parse_invoice(user),
                "confidence": 0.9,
                "notes": "Mock extraction.",
            }

        return {}

    @staticmethod
    def _parse_invoice(text: str) -> dict[str, Any]:
        pairs = _pairs(text)
        invoice: dict[str, Any] = {
            "invoice_number": None,
            "issue_date": None,
            "due_date": None,
            "currency": None,
            "supplier": {},
            "buyer": {},
            "subtotal": None,
            "discount": None,
            "tax_rate": None,
            "tax_amount": None,
            "total": None,
            "items": [],
            "field_confidence": {},
            "field_evidence": {},
        }

        for raw_key, raw_value in pairs.items():
            key = _HEADER_ALIASES.get(raw_key)
            if key is None:
                continue
            value = _clean_number(raw_value) if _NUMERIC.match(raw_value) else raw_value

            if key in {"supplier_name", "supplier_tax_id"}:
                target = "name" if key == "supplier_name" else "tax_id"
                invoice["supplier"][target] = raw_value
            elif key in {
                "subtotal",
                "discount",
                "tax_rate",
                "tax_amount",
                "total",
            }:
                invoice[key] = value
            else:
                invoice[key] = value
            invoice["field_confidence"][key] = 0.9
            invoice["field_evidence"][key] = raw_value

        for match in _ITEM_LINE.finditer(text):
            total = match.group("total")
            invoice["items"].append(
                {
                    "description": match.group("desc").strip(),
                    "quantity": _clean_number(match.group("qty")),
                    "unit_price": _clean_number(match.group("price")),
                    "line_total": _clean_number(total) if total else None,
                }
            )
        return invoice

    @staticmethod
    def dump(payload: BaseModel) -> str:  # pragma: no cover - debugging helper
        return json.dumps(payload.model_dump(mode="json"), indent=2)


__all__ = ["MockProvider"]
