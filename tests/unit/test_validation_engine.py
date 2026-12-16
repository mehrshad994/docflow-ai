"""The rule engine must be deterministic and never depend on an LLM."""

from decimal import Decimal

from models import Invoice, InvoiceLineItem
from services.validation_engine import ValidationEngine

engine = ValidationEngine(session=None)  # build_checks performs no I/O


def _invoice(**overrides) -> Invoice:
    values = {
        "invoice_number": "INV-1",
        "issue_date": "2026-12-10",
        "due_date": "2027-01-10",
        "currency": "EUR",
        "subtotal": Decimal("1000.00"),
        "discount": Decimal("50.00"),
        "tax_rate": Decimal("19.00"),
        "tax_amount": Decimal("180.50"),
        "total": Decimal("1130.50"),
    }
    values.update(overrides)
    return Invoice(**values)


def _line(**overrides) -> InvoiceLineItem:
    values = {
        "position": 1,
        "description": "Laptop",
        "quantity": Decimal("2"),
        "unit_price": Decimal("500.00"),
        "line_total": Decimal("1000.00"),
    }
    values.update(overrides)
    return InvoiceLineItem(**values)


def _by_type(checks, check_type):
    return [c for c in checks if c.type == check_type]


def test_consistent_invoice_passes_every_rule():
    checks = engine.build_checks(_invoice(), [_line()])

    failures = [c for c in checks if c.status in {"failed", "missing"}]
    assert failures == [], [f"{c.type}:{c.message}" for c in failures]


def test_total_mismatch_is_reported_with_expected_value():
    checks = engine.build_checks(_invoice(total=Decimal("1180.50")), [_line()])

    total_checks = _by_type(checks, "total")
    assert total_checks, "a wrong total must produce a finding"
    assert total_checks[0].status == "failed"
    assert total_checks[0].expected == "1130.50"
    assert total_checks[0].actual == "1180.50"


def test_line_item_arithmetic_is_checked_per_item():
    item = _line(line_total=Decimal("999.00"))
    checks = engine.build_checks(_invoice(), [item])

    failures = [c for c in _by_type(checks, "line_item_math") if c.status == "failed"]
    assert failures, "quantity x unit_price must be verified"
    assert "1000.00" in (failures[0].expected or "")


def test_tax_amount_must_match_the_rate():
    checks = engine.build_checks(_invoice(tax_amount=Decimal("100.00")), [_line()])

    tax = _by_type(checks, "tax")[0]
    assert tax.status == "failed"
    assert tax.expected == "180.50"


def test_subtotal_must_equal_the_sum_of_line_items():
    checks = engine.build_checks(_invoice(subtotal=Decimal("900.00")), [_line()])

    subtotal = _by_type(checks, "subtotal")[0]
    assert subtotal.status == "failed"
    assert subtotal.expected == "1000.00"


def test_missing_required_fields_are_flagged_as_missing():
    checks = engine.build_checks(
        _invoice(invoice_number=None, issue_date=None, currency=None, total=None),
        [_line()],
    )

    missing = [c for c in checks if c.status == "missing"]
    fields = {c.field for c in missing}
    assert {"invoice_number", "issue_date", "currency", "total"} <= fields


def test_unparseable_date_fails_the_date_rule():
    checks = engine.build_checks(_invoice(issue_date="not-a-date"), [_line()])

    date_checks = [c for c in _by_type(checks, "date_format") if c.field == "issue_date"]
    assert date_checks[0].status == "failed"


def test_invalid_currency_code_is_rejected():
    checks = engine.build_checks(_invoice(currency="EU"), [_line()])

    currency = _by_type(checks, "currency")[0]
    assert currency.status == "failed"


def test_negative_amounts_are_rejected():
    checks = engine.build_checks(_invoice(total=Decimal("-5.00")), [_line()])

    negatives = [c for c in _by_type(checks, "positive_amount") if c.status == "failed"]
    assert negatives, "a negative total must be rejected"


def test_missing_line_items_produce_a_warning_not_a_failure():
    checks = engine.build_checks(_invoice(), [])

    item_checks = _by_type(checks, "line_item_math")
    assert item_checks[0].status == "warning"


def test_zero_quantity_is_rejected():
    checks = engine.build_checks(_invoice(), [_line(quantity=Decimal("0"))])

    failures = [c for c in _by_type(checks, "positive_amount") if c.status == "failed"]
    assert any(c.field and "quantity" in c.field for c in failures)
