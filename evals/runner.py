"""Evaluation runner for DocFlow AI.

Measures three independent dimensions against an independent dataset with
hand-written ground truth (``evals/datasets`` + ``evals/expected``):

1. **Classification** - does ``document_type`` match the expected label?
2. **Extraction** - field-level precision / recall / F1 and line-item rows.
   A field that is absent from the document must come back ``null``: inventing
   a plausible value counts as a false positive.
3. **Validation** - does the rule engine flag exactly the findings declared for
   each document? This runs on the *ground truth* values, so the metric is
   deterministic and independent from extraction quality.

The runner uses the production prompts and the production provider factory, so
the numbers describe what the system would really do, but it never touches the
database: evaluation must not mutate state.

Usage:
    python scripts/run_evals.py --provider mock
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from ai.prompts import (
    CLASSIFICATION_PROMPT_VERSION,
    EXTRACTION_PROMPT_VERSION,
    build_classification_messages,
    build_extraction_messages,
)
from ai.providers import get_provider
from ai.schemas import ClassificationResult, ExtractionResult, InvoiceData
from core.config import settings
from models import Invoice, InvoiceLineItem
from services.validation_engine import ValidationEngine

EVALS_DIR = Path(__file__).resolve().parent
DATASET_PATH = EVALS_DIR / "datasets" / "invoices.jsonl"
GROUND_TRUTH_PATH = EVALS_DIR / "expected" / "invoices.json"
REPORTS_DIR = EVALS_DIR / "reports"

# Minimum acceptable quality. The offline baseline (mock provider) must stay at
# or above these numbers; a real provider has to reach the same bar before it
# is promoted (see docs/EVALUATION.md).
THRESHOLDS: dict[str, float] = {
    "classification_accuracy": 0.95,
    "extraction_micro_f1": 0.95,
    "line_item_row_f1": 0.95,
    "validation_accuracy": 0.95,
}

# Fields compared numerically (tolerance-free Decimal equality after
# normalising thousands separators).
NUMERIC_FIELDS = {
    "subtotal",
    "discount",
    "tax_rate",
    "tax_amount",
    "total",
    "quantity",
    "unit_price",
    "line_total",
}
ROW_FIELDS = ("description", "quantity", "unit_price", "line_total")


# --------------------------------------------------------------------- metrics
@dataclass
class Tally:
    """Micro-averaged counts over every declared field (or line-item row)."""

    tp: int = 0
    fp: int = 0
    fn: int = 0
    correct: int = 0
    total: int = 0

    def record(self, predicted: Any, truth: Any, equal: bool) -> None:
        self.total += 1
        if truth is None and predicted is None:
            self.correct += 1
        elif truth is None:
            self.fp += 1  # invented a value the document does not contain
        elif predicted is None:
            self.fn += 1  # missed a value that is really there
        elif equal:
            self.correct += 1
            self.tp += 1
        else:
            # A wrong value replaces the right answer and hides it at the same
            # time, so it penalises both precision and recall.
            self.fp += 1
            self.fn += 1

    @property
    def precision(self) -> float:
        return self.tp / (self.tp + self.fp) if (self.tp + self.fp) else 1.0

    @property
    def recall(self) -> float:
        return self.tp / (self.tp + self.fn) if (self.tp + self.fn) else 1.0

    @property
    def f1(self) -> float:
        if self.precision + self.recall == 0:
            return 0.0
        return 2 * self.precision * self.recall / (self.precision + self.recall)

    @property
    def accuracy(self) -> float:
        return self.correct / self.total if self.total else 1.0

    def merge(self, other: Tally) -> None:
        self.tp += other.tp
        self.fp += other.fp
        self.fn += other.fn
        self.correct += other.correct
        self.total += other.total

    def as_dict(self) -> dict[str, Any]:
        return {
            "tp": self.tp,
            "fp": self.fp,
            "fn": self.fn,
            "correct": self.correct,
            "total": self.total,
            "precision": round(self.precision, 4),
            "recall": round(self.recall, 4),
            "f1": round(self.f1, 4),
            "accuracy": round(self.accuracy, 4),
        }


def _decimal(value: Any) -> Decimal:
    return Decimal(str(value).replace(",", "").strip())


def values_equal(name: str, predicted: Any, truth: Any) -> bool:
    if predicted is None or truth is None:
        return predicted is None and truth is None
    if name in NUMERIC_FIELDS:
        try:
            return _decimal(predicted) == _decimal(truth)
        except InvalidOperation:
            return False
    return str(predicted).strip() == str(truth).strip()


def flatten_invoice(invoice: InvoiceData) -> dict[str, Any]:
    """Flat ``field_name -> value`` view, the same names used in extraction."""
    return {
        "invoice_number": invoice.invoice_number,
        "issue_date": invoice.issue_date,
        "due_date": invoice.due_date,
        "currency": invoice.currency,
        "supplier.name": invoice.supplier.name,
        "supplier.tax_id": invoice.supplier.tax_id,
        "supplier.address": invoice.supplier.address,
        "subtotal": invoice.subtotal,
        "discount": invoice.discount,
        "tax_rate": invoice.tax_rate,
        "tax_amount": invoice.tax_amount,
        "total": invoice.total,
    }


# ------------------------------------------------------------------ validation
def _check_id(check: Any) -> str:
    # ``required_field`` fires once per field, so the field name identifies the
    # finding; every other rule is unique per invoice by its type.
    return check.field if check.type == "required_field" else check.type


def _truth_invoice(fields: dict[str, Any]) -> Invoice:
    def money(name: str) -> Decimal | None:
        value = fields.get(name)
        return None if value is None else _decimal(value)

    return Invoice(
        invoice_number=fields.get("invoice_number"),
        issue_date=fields.get("issue_date"),
        due_date=fields.get("due_date"),
        currency=fields.get("currency"),
        subtotal=money("subtotal"),
        discount=money("discount"),
        tax_rate=money("tax_rate"),
        tax_amount=money("tax_amount"),
        total=money("total"),
        approval_status="pending_review",
    )


def _truth_items(rows: list[dict[str, Any]]) -> list[InvoiceLineItem]:
    items: list[InvoiceLineItem] = []
    for position, row in enumerate(rows, start=1):
        items.append(
            InvoiceLineItem(
                position=position,
                description=row.get("description"),
                quantity=_decimal(row["quantity"]) if row.get("quantity") is not None else None,
                unit_price=_decimal(row["unit_price"])
                if row.get("unit_price") is not None
                else None,
                line_total=_decimal(row["line_total"])
                if row.get("line_total") is not None
                else None,
            )
        )
    return items


def validation_findings(fields: dict[str, Any], rows: list[dict[str, Any]]) -> dict[str, list[str]]:
    """Run the deterministic rule engine over the ground-truth invoice."""
    checks = ValidationEngine(session=None).build_checks(
        _truth_invoice(fields), _truth_items(rows)
    )
    grouped: dict[str, set[str]] = {"failed": set(), "missing": set(), "warning": set()}
    for check in checks:
        if check.status in grouped:
            grouped[check.status].add(_check_id(check))
    return {key: sorted(value) for key, value in grouped.items()}


# ----------------------------------------------------------------- evaluation
@dataclass
class CaseOutcome:
    report: dict[str, Any]
    classification_correct: bool
    fields: Tally | None = None
    rows: Tally | None = None
    rows_exact: bool | None = None
    validation_match: bool | None = None
    failed_reasons: list[str] = field(default_factory=list)


async def _classify(provider: Any, text: str) -> tuple[ClassificationResult, int]:
    system, user = build_classification_messages(text)
    started = time.perf_counter()
    result = await provider.generate_structured(
        system=system, user=user, schema=ClassificationResult
    )
    return result, int((time.perf_counter() - started) * 1000)


async def _extract(provider: Any, text: str) -> tuple[ExtractionResult, int]:
    system, user = build_extraction_messages(text)
    started = time.perf_counter()
    result = await provider.generate_structured(system=system, user=user, schema=ExtractionResult)
    return result, int((time.perf_counter() - started) * 1000)


async def evaluate_case(provider: Any, case: dict[str, Any], truth: dict[str, Any]) -> CaseOutcome:
    text = case["text"]
    classification, classify_ms = await _classify(provider, text)
    expected_type = truth["document_type"]
    predicted_type = str(classification.document_type)
    classification_correct = predicted_type == expected_type

    report: dict[str, Any] = {
        "id": case["id"],
        "tags": case.get("tags", []),
        "classification": {
            "expected": expected_type,
            "predicted": predicted_type,
            "correct": classification_correct,
            "confidence": classification.confidence,
            "latency_ms": classify_ms,
        },
    }
    reasons: list[str] = []
    if not classification_correct:
        reasons.append(f"classification: expected {expected_type}, got {predicted_type}")

    outcome_fields: Tally | None = None
    outcome_rows: Tally | None = None
    rows_exact: bool | None = None
    validation_match: bool | None = None

    if "fields" in truth:
        expected_fields: dict[str, Any] = truth["fields"]
        skip = set(truth.get("skip_fields", []))
        extraction, extract_ms = await _extract(provider, text)
        predicted_fields = flatten_invoice(extraction.invoice)

        field_tally = Tally()
        skipped: list[str] = []
        details: dict[str, Any] = {}
        for name, expected_value in expected_fields.items():
            predicted_value = predicted_fields.get(name)
            if name in skip:
                skipped.append(name)
                details[name] = {
                    "predicted": _json(predicted_value),
                    "expected": _json(expected_value),
                    "skipped": True,
                }
                continue
            equal = values_equal(name, predicted_value, expected_value)
            field_tally.record(predicted_value, expected_value, equal)
            details[name] = {
                "predicted": _json(predicted_value),
                "expected": _json(expected_value),
                "match": equal,
            }
            if not equal:
                reasons.append(
                    f"field {name}: expected {_json(expected_value)}, got {_json(predicted_value)}"
                )
        outcome_fields = field_tally

        row_tally = Tally()
        expected_rows: list[dict[str, Any]] = truth.get("line_items", [])
        predicted_rows = extraction.invoice.items
        for index in range(max(len(expected_rows), len(predicted_rows))):
            expected_row = expected_rows[index] if index < len(expected_rows) else None
            predicted_row = predicted_rows[index] if index < len(predicted_rows) else None
            if expected_row is None:
                row_tally.record("extra-row", None, False)
                reasons.append(f"line item {index + 1}: unexpected extra row")
                continue
            if predicted_row is None:
                row_tally.record(None, "row", False)
                reasons.append(f"line item {index + 1}: missing row")
                continue
            predicted_view = flatten_row(predicted_row)
            equal = all(
                values_equal(key, predicted_view.get(key), expected_row.get(key))
                for key in ROW_FIELDS
                if key in expected_row
            )
            row_tally.record(predicted_view, expected_row, equal)
            if not equal:
                reasons.append(
                    f"line item {index + 1}: expected {expected_row}, got {predicted_view}"
                )
        rows_exact = len(expected_rows) == len(predicted_rows) and row_tally.fp == 0 and row_tally.fn == 0
        outcome_rows = row_tally

        report["extraction"] = {
            "latency_ms": extract_ms,
            "fields_checked": field_tally.total,
            "fields_skipped": skipped,
            "metrics": field_tally.as_dict(),
            "line_items": {
                "expected": len(expected_rows),
                "predicted": len(predicted_rows),
                "exact": rows_exact,
                "metrics": row_tally.as_dict(),
            },
            "fields": details,
        }

        if "validation" in truth:
            expected_validation = truth["validation"]
            predicted_validation = validation_findings(
                expected_fields, truth.get("line_items", [])
            )
            validation_match = all(
                set(predicted_validation[key]) == set(expected_validation[key])
                for key in ("failed", "missing", "warning")
            )
            report["validation"] = {
                "expected": expected_validation,
                "predicted": predicted_validation,
                "match": validation_match,
            }
            if not validation_match:
                reasons.append(
                    f"validation: expected {expected_validation}, got {predicted_validation}"
                )

    return CaseOutcome(
        report=report,
        classification_correct=classification_correct,
        fields=outcome_fields,
        rows=outcome_rows,
        rows_exact=rows_exact,
        validation_match=validation_match,
        failed_reasons=reasons,
    )


def _json(value: Any) -> Any:
    if isinstance(value, Decimal):
        return str(value)
    return value


def flatten_row(row: Any) -> dict[str, Any]:
    return {
        "description": row.description,
        "quantity": _json(row.quantity),
        "unit_price": _json(row.unit_price),
        "line_total": _json(row.line_total),
    }


def load_dataset(path: Path = DATASET_PATH) -> list[dict[str, Any]]:
    cases: list[dict[str, Any]] = []
    seen: set[str] = set()
    for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        line = line.strip()
        if not line:
            continue
        case = json.loads(line)
        case_id = case.get("id")
        if not case_id or case_id in seen:
            raise ValueError(f"{path}:{line_number}: missing or duplicate case id {case_id!r}")
        if not str(case.get("text", "")).strip():
            raise ValueError(f"{path}:{line_number}: case {case_id} has no document text")
        seen.add(case_id)
        cases.append(case)
    if not cases:
        raise ValueError(f"{path}: dataset is empty")
    return cases


def load_ground_truth(path: Path = GROUND_TRUTH_PATH) -> dict[str, dict[str, Any]]:
    truth = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(truth, dict) or not truth:
        raise ValueError(f"{path}: ground truth must be a non-empty object")
    return truth


def validate_alignment(
    cases: list[dict[str, Any]], truth: dict[str, dict[str, Any]]
) -> None:
    """Dataset and ground truth must describe exactly the same case ids."""
    case_ids = {case["id"] for case in cases}
    missing = case_ids - set(truth)
    extra = set(truth) - case_ids
    if missing:
        raise ValueError(f"ground truth is missing cases: {sorted(missing)}")
    if extra:
        raise ValueError(f"ground truth has unknown cases: {sorted(extra)}")


async def run_evaluation(
    *,
    provider_name: str | None = None,
    report_path: Path | None = None,
) -> dict[str, Any]:
    """Evaluate the configured provider and return the report as a dict."""
    cases = load_dataset()
    truth = load_ground_truth()
    validate_alignment(cases, truth)

    provider = get_provider(provider_name)
    model = "mock-1" if provider.name == "mock" else settings.ai_model
    try:
        outcomes = [await evaluate_case(provider, case, truth[case["id"]]) for case in cases]
    finally:
        await provider.aclose()

    classification_hits = sum(1 for outcome in outcomes if outcome.classification_correct)
    field_tally = Tally()
    row_tally = Tally()
    validation_outcomes = [
        outcome.validation_match
        for outcome in outcomes
        if outcome.validation_match is not None
    ]

    for outcome in outcomes:
        if outcome.fields is not None:
            field_tally.merge(outcome.fields)
        if outcome.rows is not None:
            row_tally.merge(outcome.rows)

    metrics = {
        "classification_accuracy": round(classification_hits / len(outcomes), 4),
        "extraction_field_accuracy": round(field_tally.accuracy, 4),
        "extraction_micro_precision": round(field_tally.precision, 4),
        "extraction_micro_recall": round(field_tally.recall, 4),
        "extraction_micro_f1": round(field_tally.f1, 4),
        "line_item_row_precision": round(row_tally.precision, 4),
        "line_item_row_recall": round(row_tally.recall, 4),
        "line_item_row_f1": round(row_tally.f1, 4),
        "validation_accuracy": (
            round(sum(1 for match in validation_outcomes if match) / len(validation_outcomes), 4)
            if validation_outcomes
            else 1.0
        ),
    }
    failed_cases = {
        outcome.report["id"]: outcome.failed_reasons
        for outcome in outcomes
        if outcome.failed_reasons
    }
    passed = all(metrics[name] >= threshold for name, threshold in THRESHOLDS.items())

    report: dict[str, Any] = {
        "generated_at": datetime.now(UTC).isoformat(),
        "provider": provider.name,
        "model": model,
        "prompt_versions": {
            "classification": CLASSIFICATION_PROMPT_VERSION,
            "extraction": EXTRACTION_PROMPT_VERSION,
        },
        "dataset": {"cases": len(cases), "ground_truth_cases": len(truth)},
        "metrics": metrics,
        "thresholds": THRESHOLDS,
        "failed_cases": failed_cases,
        "passed": passed,
        "cases": [outcome.report for outcome in outcomes],
    }

    destination = report_path or (REPORTS_DIR / "latest.json")
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    report["report_path"] = str(destination)
    return report


__all__ = [
    "DATASET_PATH",
    "GROUND_TRUTH_PATH",
    "REPORTS_DIR",
    "THRESHOLDS",
    "load_dataset",
    "load_ground_truth",
    "run_evaluation",
    "validate_alignment",
]
