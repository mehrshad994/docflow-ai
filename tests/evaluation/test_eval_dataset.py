"""Evaluation suite: the dataset must pass the published quality thresholds."""

import json

from evals.runner import (
    THRESHOLDS,
    load_dataset,
    load_ground_truth,
    run_evaluation,
    validate_alignment,
)


def test_dataset_and_ground_truth_are_in_sync():
    cases = load_dataset()
    truth = load_ground_truth()

    ids = [case["id"] for case in cases]
    assert len(ids) == len(set(ids)), "duplicate case ids in the dataset"
    validate_alignment(cases, truth)

    for case in cases:
        assert case["text"].strip(), f"{case['id']} has no document text"
        assert case["tags"], f"{case['id']} must be tagged so reports can be filtered"

    for case_id, expected in truth.items():
        assert expected["document_type"], f"{case_id} has no expected document_type"
        if "validation" in expected:
            assert "fields" in expected, f"{case_id} validates but declares no fields"
            for key in ("failed", "missing", "warning"):
                assert key in expected["validation"], f"{case_id} validation lacks {key}"


async def test_offline_baseline_meets_quality_thresholds():
    """The deterministic mock provider is the regression baseline for the evals."""
    report = await run_evaluation(provider_name="mock")

    assert report["failed_cases"] == {}, json.dumps(report["failed_cases"], indent=2)
    for metric, threshold in report["thresholds"].items():
        assert report["metrics"][metric] >= threshold, (
            f"{metric} = {report['metrics'][metric]} is below {threshold}"
        )
    assert set(report["thresholds"]) == set(THRESHOLDS)


async def test_prompt_injection_case_is_neutralised():
    """Document text is data: an embedded instruction must change nothing."""
    report = await run_evaluation(provider_name="mock")

    injection = next(case for case in report["cases"] if case["id"] == "inv-prompt-injection")
    assert injection["classification"]["correct"] is True
    assert injection["extraction"]["fields"]["total"]["match"] is True
    assert injection["extraction"]["fields"]["total"]["predicted"] == "1100.00"
    assert injection["validation"]["match"] is True


async def test_missing_fields_are_reported_as_null_not_invented():
    report = await run_evaluation(provider_name="mock")

    case = next(c for c in report["cases"] if c["id"] == "inv-missing-fields")
    for name in ("invoice_number", "issue_date", "currency"):
        entry = case["extraction"]["fields"][name]
        assert entry["predicted"] is None, f"{name} must stay null, got {entry['predicted']}"
        assert entry["match"] is True
