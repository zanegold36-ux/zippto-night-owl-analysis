#!/usr/bin/env python3
"""Run the full Zippto Night Owl analysis from the supplied source files."""

from __future__ import annotations

import argparse
from pathlib import Path

from analysis_engine import run_analysis


PROJECT_DIR = Path(__file__).resolve().parent
DEFAULT_DATA_DIR = PROJECT_DIR.parent / "1797833337810-zippto_night_owl_v1.1"
OUTPUT_DIR = PROJECT_DIR / "outputs"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=DEFAULT_DATA_DIR,
        help="Directory containing orders.csv and the supplied dimension/cost files.",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=OUTPUT_DIR,
        help="Where generated tables, SQL, and reports are written.",
    )
    parser.add_argument(
        "--resamples",
        type=int,
        default=1200,
        help="Bootstrap/permutation draws for ratio metric inference.",
    )
    args = parser.parse_args()

    results = run_analysis(args.data_dir, args.output_dir, resamples=args.resamples)
    from make_report import build_reports

    build_reports(results, args.output_dir)
    print("Answer table:")
    print(results["answers"][["question_number", "answer"]].to_string(index=False))
    print(f"\nOutputs written to {args.output_dir.resolve()}")


if __name__ == "__main__":
    main()
