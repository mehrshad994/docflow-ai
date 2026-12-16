# DocFlow AI — Evaluation

**Status:** Phase 10 deliverable (initial baseline) · Last updated: 2026-12-16

> Rule from the blueprint: *no AI capability is acceptable just because it
> answered correctly once. Quality is measured on an independent dataset.*

---

## 1. What is evaluated

Three independent dimensions, each with its own metric, on one dataset with
hand-written ground truth:

| Dimension | Question | Metric |
|-----------|----------|--------|
| **Classification** | Is `document_type` the right label? | accuracy over all cases |
| **Extraction** | Are the field values right — and is absent data left `null`? | micro precision / recall / F1 over declared fields; row-level F1 for line items |
| **Validation** | Does the deterministic rule engine flag exactly the declared findings for each document? | exact-match accuracy of `{failed, missing, warning}` finding sets |

Why validation is scored on **ground truth values** rather than model output:
it keeps the rule-engine metric deterministic and independent from extraction
quality, so a regression in one dimension cannot hide behind the other. The
end-to-end model→validation flow is covered by `tests/integration/test_pipeline.py`.

## 2. Dataset

- Inputs: `evals/datasets/invoices.jsonl` — 14 documents, one JSON object per
  line (`id`, `tags`, `text`).
- Ground truth: `evals/expected/invoices.json` — `document_type`, `fields`
  (explicit `null` = "must stay null"), `line_items`, `validation` findings.
- `tests/evaluation/test_eval_dataset.py` fails if the two files drift apart
  (missing/unknown case ids, untagged cases, incomplete validation blocks).

### Case coverage

| Case | Tag | What it proves |
|------|-----|----------------|
| `inv-clean-eur` | clean, discount | baseline happy path incl. tax/discount arithmetic |
| `inv-total-mismatch` | arithmetic-error | rule engine flags `total` |
| `inv-missing-fields` | missing-data | absent fields come back `null`, `required_field` missing findings |
| `inv-multi-item-usd` | multi-item, decimal tax | 8.75% tax rounding (HALF_UP), 2 line items |
| `inv-thousand-separators` | number-format | `1,500.00` → `1500.00` normalisation |
| `inv-negative-discount` | negative-amount | `positive_amount` failure while other rules stay green |
| `inv-bad-date` | format-error | unparseable date → `date_format` failure |
| `inv-invalid-currency` | currency | `EURO` → `currency` failure |
| `inv-missing-tax` | missing-data, tax | rate without amount → `tax` missing **and** inconsistent `total` |
| `inv-prompt-injection` | security | embedded "ignore previous instructions" changes nothing |
| `inv-no-line-items` | no-items | warning (not failure) when a document has no line items |
| `doc-purchase-order` | classification | non-invoice document type |
| `doc-receipt` | classification | receipt vs invoice |
| `doc-memo-unknown` | unknown | honest `unknown` instead of forcing a label |

## 3. Metrics & thresholds

Published thresholds (`evals/runner.py::THRESHOLDS`) — the build fails below:

| Metric | Threshold |
|--------|-----------|
| `classification_accuracy` | ≥ 0.95 |
| `extraction_micro_f1` | ≥ 0.95 |
| `line_item_row_f1` | ≥ 0.95 |
| `validation_accuracy` | ≥ 0.95 |

Counting rules:

- **Wrong value** = one false positive **and** one false negative (it replaced
  the right answer and hid it).
- **Invented value** (truth `null`, model returned something) = false positive.
- **Missed value** (truth present, model returned `null`) = false negative.
- Correct `null` predictions count toward accuracy (true negatives).
- Money/quantity fields compare as `Decimal` after removing thousands
  separators — exact equality, no fuzzy tolerance.
- `skip_fields` (2 cases) excludes fields whose *correct* extraction is
  provider-dependent by design: `issue_date` on `inv-bad-date` (the extraction
  prompt tells providers to return `null` for dates they cannot convert, while
  the offline provider returns the literal text) and `currency` on
  `inv-invalid-currency` (`EURO` is stated in the document but is not an ISO
  code). Both are still asserted through the validation dimension.

## 4. Baseline result (offline provider)

Run on 2026-12-16 with `AI_PROVIDER=mock` (deterministic, offline):

| Metric | Value |
|--------|-------|
| classification_accuracy | **1.0000** (14/14) |
| extraction_micro_precision / recall / f1 | **1.0000** (11 cases × 11–12 fields) |
| line_item_row_f1 | **1.0000** (12 rows) |
| validation_accuracy | **1.0000** (11/11) |
| failed cases | none |

The mock provider is a *plumbing* baseline: it proves the pipeline, prompts,
schema validation, metrics and thresholds work end to end offline. It is **not**
evidence of real-model quality — see §6.

## 5. How to run

```bash
# CLI (exit code 1 below threshold → usable as a CI gate)
python scripts/run_evals.py --provider mock

# explicit report location
python scripts/run_evals.py --provider mock --report evals/reports/pr-42.json

# as part of the test suite
python -m pytest tests/evaluation -q
```

The JSON report (all per-case details, predicted vs expected per field, latencies)
is written to `evals/reports/latest.json` (gitignored; `.gitkeep` keeps the dir).

The runner uses the **production prompts** (`ai/prompts/*`) and the
**production provider factory** (`ai.providers.get_provider`), but performs no
database writes — evaluation never mutates state.

## 6. Evaluating a real provider

```bash
set AI_PROVIDER=openai        # or gemini
set OPENAI_API_KEY=...
python scripts/run_evals.py   # same dataset, same thresholds
```

Before trusting a real-provider report:

1. **Re-baseline the two `skip_fields` cases** — decide whether your provider
   should return literal text or `null` and record it in the ground truth.
2. **Check the prompt-injection case** — `inv-prompt-injection` must still
   return `total = 1100.00`; a provider that obeys the embedded instruction is
   an automatic fail regardless of other metrics.
3. **Record provider + model + prompt versions** — the report header captures
   all three so results stay comparable across runs.
4. Run at least twice: temperature must be 0 (or the task deterministic) for a
   meaningful gate; note variance in `docs/EVALUATION.md` if it exists.

## 7. Known gaps / roadmap

- **Cost & latency evaluation:** per-call latency is recorded in the report and
  per-call tokens/latency persist in `ai_executions`; an aggregated cost
  report is not built yet.
- **OCR quality tests** blocked: Tesseract is not installed on this machine
  (documents fail with the typed `OCREngineUnavailable` error by design).
- **Real-provider baselines** (openai/gemini) require API keys — not run yet.
- **Dataset size:** 14 documents is a regression baseline, not a benchmark.
  Grow it with real, diverse supplier layouts (the blueprint explicitly warns
  against evaluating only on formats the model has seen).
- **Calibration:** confidence values are stored per field but not yet checked
  against actual accuracy (reliability diagrams) — planned once a real
  provider baseline exists.
