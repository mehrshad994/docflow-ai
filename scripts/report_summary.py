"""Report helpers for the latest evaluation run (local diagnostics)."""

import json
from pathlib import Path

REPORT = Path("evals/reports/latest.json")


def main() -> None:
    report = json.loads(REPORT.read_text(encoding="utf-8"))
    print(f"provider={report['provider']} model={report['model']} cases={report['dataset']['cases']}")
    print("--- classification errors ---")
    for case in report.get("cases", []):
        classification = case.get("classification") or {}
        if classification and not classification.get("correct"):
            print(
                case["id"],
                "| expected",
                classification["expected"],
                "| got",
                classification["predicted"],
                "| conf",
                classification["confidence"],
            )
    print("--- per-case scores ---")
    for case in report.get("cases", []):
        fields = case.get("fields") or {}
        validation = case.get("validation") or {}
        print(
            f"{case['id']:26} f1={fields.get('micro_f1')} "
            f"rows={case.get('rows', {}).get('f1') if isinstance(case.get('rows'), dict) else None} "
            f"valid={validation.get('match')}"
        )


if __name__ == "__main__":
    main()
