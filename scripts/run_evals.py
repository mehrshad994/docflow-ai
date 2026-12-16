"""Run the DocFlow AI evaluation dataset against the configured provider.

Examples:
    python scripts/run_evals.py                     # provider from settings
    python scripts/run_evals.py --provider mock     # offline baseline
    python scripts/run_evals.py --report evals/reports/pr-12.json

Exit code is 0 only when every metric meets its threshold, so this command can
gate CI the same way the test suite does.
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from evals.runner import THRESHOLDS, run_evaluation  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="Evaluate extraction/classification quality.")
    parser.add_argument(
        "--provider",
        default=None,
        help="Provider to evaluate (mock, openai, gemini). Defaults to AI_PROVIDER.",
    )
    parser.add_argument(
        "--report",
        default=None,
        help="Where to write the JSON report. Defaults to evals/reports/latest.json.",
    )
    args = parser.parse_args()

    report = asyncio.run(
        run_evaluation(
            provider_name=args.provider,
            report_path=Path(args.report) if args.report else None,
        )
    )

    print(f"provider={report['provider']} model={report['model']} cases={report['dataset']['cases']}")
    print("")
    print(f"{'metric':34} {'value':>8} {'threshold':>10}  ok")
    for name, threshold in THRESHOLDS.items():
        value = report["metrics"][name]
        status = "PASS" if value >= threshold else "FAIL"
        print(f"{name:34} {value:>8.4f} {threshold:>10.2f}  {status}")

    if report["failed_cases"]:
        print("")
        print("cases with mismatches:")
        for case_id, reasons in report["failed_cases"].items():
            print(f"  - {case_id}")
            for reason in reasons:
                print(f"      {reason}")

    print("")
    print(f"report: {report['report_path']}")
    print("OVERALL:", "PASS" if report["passed"] else "FAIL")
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
