"""Rule based validation engine.

This is deliberately **not** LLM-backed: arithmetic and format checks must be
deterministic, explainable and identical on every run. The engine only
produces findings; persisting them is the caller's job so the same rules can be
re-run after a reviewer edits a field.
"""

from dataclasses import dataclass
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from models import Document, Invoice, InvoiceLineItem, ValidationResult

CENT = Decimal("0.01")
ZERO = Decimal("0")

_DATE_FORMATS = ("%Y-%m-%d", "%Y/%m/%d", "%d/%m/%Y", "%d.%m.%Y", "%m/%d/%Y")


@dataclass
class Check:
    type: str
    status: str  # passed | failed | warning | missing
    message: str
    field: str | None = None
    expected: str | None = None
    actual: str | None = None
    details: dict[str, Any] | None = None

    @property
    def passed(self) -> bool:
        return self.status == "passed"


def _money(value: Decimal | None) -> str | None:
    return None if value is None else str(value.quantize(CENT, rounding=ROUND_HALF_UP))


def _is_close(left: Decimal, right: Decimal, tolerance: Decimal = CENT) -> bool:
    return abs(left - right) <= tolerance


def parse_date(value: str | None) -> datetime | None:
    if not value:
        return None
    text = value.strip()
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue
    return None


class ValidationEngine:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    def build_checks(self, invoice: Invoice, items: list[InvoiceLineItem]) -> list[Check]:
        """Pure function: all findings for one invoice, no I/O involved."""
        checks: list[Check] = []

        # --- Required fields -------------------------------------------------
        if not invoice.invoice_number:
            checks.append(
                Check(
                    type="required_field",
                    status="missing",
                    field="invoice_number",
                    message="Invoice number is missing.",
                )
            )
        else:
            checks.append(
                Check(
                    type="required_field",
                    status="passed",
                    field="invoice_number",
                    message="Invoice number present.",
                    actual=invoice.invoice_number,
                )
            )

        checks.append(self._check_required("total", invoice.total, money=True))
        checks.append(self._check_required("currency", invoice.currency))
        checks.append(self._check_required("issue_date", invoice.issue_date))

        # --- Dates -----------------------------------------------------------
        for name, value in (("issue_date", invoice.issue_date), ("due_date", invoice.due_date)):
            if not value:
                continue
            if parse_date(value) is None:
                checks.append(
                    Check(
                        type="date_format",
                        status="failed",
                        field=name,
                        message=f"'{value}' is not a recognized date.",
                        actual=value,
                        expected="YYYY-MM-DD",
                    )
                )
            else:
                checks.append(
                    Check(
                        type="date_format",
                        status="passed",
                        field=name,
                        message="Date format valid.",
                        actual=value,
                    )
                )

        # --- Currency --------------------------------------------------------
        if invoice.currency:
            code = invoice.currency.strip()
            if len(code) != 3 or not code.isalpha():
                checks.append(
                    Check(
                        type="currency",
                        status="failed",
                        field="currency",
                        message="Currency must be a 3-letter ISO code.",
                        actual=code,
                        expected="ISO-4217 (3 letters)",
                    )
                )
            else:
                checks.append(
                    Check(
                        type="currency",
                        status="passed",
                        field="currency",
                        message="Currency code valid.",
                        actual=code.upper(),
                    )
                )

        # --- Non-negative amounts -------------------------------------------
        for name in ("subtotal", "discount", "tax_amount", "total"):
            value: Decimal | None = getattr(invoice, name)
            if value is None:
                continue
            if value < ZERO:
                checks.append(
                    Check(
                        type="positive_amount",
                        status="failed",
                        field=name,
                        message=f"{name} must not be negative.",
                        actual=str(value),
                        expected=">= 0",
                    )
                )

        # --- Line item arithmetic -------------------------------------------
        if not items:
            checks.append(
                Check(
                    type="line_item_math",
                    status="warning",
                    field="items",
                    message="No line items were extracted.",
                )
            )

        computed_total = ZERO
        has_computed_total = bool(items)
        for index, item in enumerate(items, start=1):
            label = f"items[{index}]"
            if item.quantity is not None and item.quantity <= ZERO:
                checks.append(
                    Check(
                        type="positive_amount",
                        status="failed",
                        field=f"{label}.quantity",
                        message="Quantity must be greater than zero.",
                        actual=str(item.quantity),
                        expected="> 0",
                    )
                )

            if (
                item.quantity is not None
                and item.unit_price is not None
                and item.line_total is not None
            ):
                expected = (item.quantity * item.unit_price) - (item.discount or ZERO)
                if not _is_close(expected, item.line_total):
                    checks.append(
                        Check(
                            type="line_item_math",
                            status="failed",
                            field=f"{label}.line_total",
                            message="quantity x unit_price - discount does not equal line_total.",
                            expected=_money(expected),
                            actual=_money(item.line_total),
                        )
                    )
                else:
                    checks.append(
                        Check(
                            type="line_item_math",
                            status="passed",
                            field=f"{label}.line_total",
                            message="Line item arithmetic is consistent.",
                            expected=_money(expected),
                            actual=_money(item.line_total),
                        )
                    )

            if item.line_total is not None:
                computed_total += item.line_total
            else:
                has_computed_total = False

        # --- Subtotal --------------------------------------------------------
        if has_computed_total and items and invoice.subtotal is not None:
            if not _is_close(computed_total, invoice.subtotal):
                checks.append(
                    Check(
                        type="subtotal",
                        status="failed",
                        field="subtotal",
                        message="Sum of line totals does not equal the stated subtotal.",
                        expected=_money(computed_total),
                        actual=_money(invoice.subtotal),
                    )
                )
            else:
                checks.append(
                    Check(
                        type="subtotal",
                        status="passed",
                        field="subtotal",
                        message="Subtotal matches the sum of line items.",
                        expected=_money(computed_total),
                        actual=_money(invoice.subtotal),
                    )
                )

        # --- Tax -------------------------------------------------------------
        base = invoice.subtotal
        if base is None and has_computed_total and items:
            base = computed_total
        if base is not None and invoice.tax_rate is not None:
            taxable = base - (invoice.discount or ZERO)
            expected_tax = (taxable * invoice.tax_rate / Decimal(100)).quantize(
                CENT, rounding=ROUND_HALF_UP
            )
            if invoice.tax_amount is None:
                checks.append(
                    Check(
                        type="tax",
                        status="missing",
                        field="tax_amount",
                        message="Tax rate is present but tax amount is missing.",
                        expected=_money(expected_tax),
                    )
                )
            elif not _is_close(expected_tax, invoice.tax_amount):
                checks.append(
                    Check(
                        type="tax",
                        status="failed",
                        field="tax_amount",
                        message="Tax amount does not match the stated tax rate.",
                        expected=_money(expected_tax),
                        actual=_money(invoice.tax_amount),
                        details={"tax_rate": str(invoice.tax_rate)},
                    )
                )
            else:
                checks.append(
                    Check(
                        type="tax",
                        status="passed",
                        field="tax_amount",
                        message="Tax amount matches the tax rate.",
                        expected=_money(expected_tax),
                        actual=_money(invoice.tax_amount),
                    )
                )

        # --- Total -----------------------------------------------------------
        if invoice.total is not None:
            components: list[Decimal] = []
            if invoice.subtotal is not None:
                components.append(invoice.subtotal)
            elif has_computed_total and items:
                components.append(computed_total)
            if invoice.tax_amount is not None:
                components.append(invoice.tax_amount)

            if components:
                expected_total = sum(components, ZERO) - (invoice.discount or ZERO)
                if not _is_close(expected_total, invoice.total):
                    checks.append(
                        Check(
                            type="total",
                            status="failed",
                            field="total",
                            message="subtotal - discount + tax does not equal the stated total.",
                            expected=_money(expected_total),
                            actual=_money(invoice.total),
                        )
                    )
                else:
                    checks.append(
                        Check(
                            type="total",
                            status="passed",
                            field="total",
                            message="Total is internally consistent.",
                            expected=_money(expected_total),
                            actual=_money(invoice.total),
                        )
                    )

        return checks

    def _check_required(self, name: str, value: Any, *, money: bool = False) -> Check:
        if value is None or (isinstance(value, str) and not value.strip()):
            return Check(
                type="required_field",
                status="missing",
                field=name,
                message=f"{name} is missing.",
            )
        return Check(
            type="required_field",
            status="passed",
            field=name,
            message=f"{name} present.",
            actual=str(value),
        )

    async def validate_invoice(
        self,
        *,
        document: Document,
        invoice: Invoice,
        replace_existing: bool = True,
    ) -> list[ValidationResult]:
        """Run every rule and persist the findings for the document."""
        items = list(
            (
                await self._session.scalars(
                    select(InvoiceLineItem)
                    .where(InvoiceLineItem.invoice_id == invoice.id)
                    .order_by(InvoiceLineItem.position)
                )
            ).all()
        )
        checks = self.build_checks(invoice, items)

        if replace_existing:
            # Duplicate findings are produced by the duplicate detector and
            # must survive a re-validation.
            await self._session.execute(
                delete(ValidationResult).where(
                    ValidationResult.document_id == document.id,
                    ValidationResult.validation_type != "duplicate",
                )
            )

        results = [
            ValidationResult(
                document_id=document.id,
                validation_type=check.type,
                field=check.field,
                status=check.status,
                expected_value=check.expected,
                actual_value=check.actual,
                message=check.message,
                details=check.details,
            )
            for check in checks
        ]
        self._session.add_all(results)
        await self._session.flush()
        return results

    @staticmethod
    def has_blocking_issues(results: list[ValidationResult]) -> bool:
        """True when a human must look at the document before it is trusted."""
        return any(r.status in {"failed", "missing"} for r in results)


__all__ = ["CENT", "Check", "ValidationEngine", "parse_date"]
