"""Per-field signal maps: wire form (provider) → mapping (pipeline).

Gemini cannot fill a free-form object, so ``field_confidence`` and
``field_evidence`` travel as arrays of ``{"field", "value"}`` entries and are
folded into mappings at the schema boundary. These tests pin down the two
provider shapes and the key-name normalization that keeps every signal
attached to the field the pipeline looks up.
"""

import json

from ai.schemas import ExtractionResult, InvoiceData


def test_array_wire_form_folds_into_mapping() -> None:
    """The provider's array form becomes the dict the pipeline reads."""
    data = InvoiceData.model_validate(
        {
            "invoice_number": "INV-1",
            "field_confidence": [
                {"field": "invoice_number", "value": 0.95},
                {"field": "total", "value": 1.0},
            ],
            "field_evidence": [
                {"field": "invoice_number", "value": "INV-1"},
                {"field": "total", "value": "1130.50"},
            ],
        }
    )
    assert data.field_confidence == {"invoice_number": 0.95, "total": 1.0}
    assert data.field_evidence == {"invoice_number": "INV-1", "total": "1130.50"}


def test_plain_dict_form_passes_through() -> None:
    """What the mock provider emits must validate unchanged."""
    data = InvoiceData.model_validate(
        {
            "field_confidence": {"total": 0.9},
            "field_evidence": {"total": "1130.50"},
        }
    )
    assert data.field_confidence == {"total": 0.9}
    assert data.field_evidence == {"total": "1130.50"}


def test_signal_keys_are_normalized_to_pipeline_lookups() -> None:
    """Model-invented key spellings land on the pipeline's own key names."""
    data = InvoiceData.model_validate(
        {
            "field_confidence": [
                {"field": "supplier.name", "value": 0.9},  # party prefix
                {"field": "Supplier Tax ID", "value": 0.8},  # spaces + case
                {"field": "items[1].description", "value": 0.95},  # dotted item
                {"field": "items[1]_quantity", "value": 0.85},  # underscored item
                {"field": "line_items[2].total", "value": 0.7},  # alias
                {"field": "ghost", "value": None},  # null carries nothing
            ]
        }
    )
    assert data.field_confidence == {
        "supplier_name": 0.9,
        "supplier_tax_id": 0.8,
        "items[1].description": 0.95,
        "items[1].quantity": 0.85,
        "items[2].total": 0.7,
    }


def test_signal_entries_without_a_name_are_dropped() -> None:
    """Entries that cannot be attached to a field never reach the mapping."""
    data = InvoiceData.model_validate(
        {
            "field_evidence": [
                {"field": "", "value": "orphan"},
                {"value": "anonymous"},
                {"field": "total", "value": "1130.50"},
            ]
        }
    )
    assert data.field_evidence == {"total": "1130.50"}


def test_extraction_result_round_trips_signal_arrays_from_json() -> None:
    """The full response shape a provider returns validates end to end."""
    raw = json.dumps(
        {
            "invoice": {
                "invoice_number": "INV-1",
                "field_confidence": [{"field": "total", "value": 1.0}],
                "field_evidence": [{"field": "total", "value": "1130.50"}],
            },
            "confidence": 0.9,
            "notes": "ok",
        }
    )
    result = ExtractionResult.model_validate_json(raw)
    assert result.invoice.field_confidence == {"total": 1.0}
    assert result.invoice.field_evidence == {"total": "1130.50"}
