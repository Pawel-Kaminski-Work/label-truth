"""Run the pipeline on one bronze snapshot: silver, gold and the numbers for the page.

    python -m label_truth.pipeline.run --bronze data/bronze/products.parquet --out data

Writes data/silver/products, data/gold/findings (Parquet) and data/gold/metrics.json.
The JSON is written even when an expectation fails, so a failed run can be inspected;
the command then exits with status 1.
"""

from __future__ import annotations

import argparse
import json
import time
from datetime import UTC, date, datetime
from pathlib import Path

from label_truth.ingest.snapshot import SOURCE_URL
from label_truth.pipeline import gold, quality, silver
from label_truth.pipeline.spark import get_spark
from label_truth.report import write_step_summary

METRICS_SCHEMA = 1


def run(bronze_path: str, out: Path, snapshot_date: date, min_products: int) -> dict:
    spark = get_spark()
    started = time.perf_counter()

    bronze = spark.read.parquet(bronze_path)
    bronze_rows = bronze.count()

    silver_path = str(out / "silver" / "products")
    silver.build_silver(bronze, snapshot_date).write.mode("overwrite").parquet(silver_path)
    products = spark.read.parquet(silver_path)

    checked = gold.checked_products(products).cache()
    gold.findings(checked).write.mode("overwrite").parquet(str(out / "gold" / "findings"))
    numbers = gold.daily_numbers(products, checked)
    checked.unpersist()

    expectations = quality.silver_expectations(
        bronze_rows, products, min_products
    ) + quality.number_expectations(numbers)
    return {
        "schema": METRICS_SCHEMA,
        "snapshot_date": snapshot_date.isoformat(),
        "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "source": {
            "name": "Open Food Facts",
            "url": SOURCE_URL,
            "licence": "Open Database License (ODbL) 1.0",
        },
        "numbers": numbers,
        "quality": [e.as_dict() for e in expectations],
        "seconds": round(time.perf_counter() - started, 1),
    }


def summary_lines(metrics: dict) -> list[str]:
    n = metrics["numbers"]
    lines = [
        f"### Pipeline, snapshot of {metrics['snapshot_date']}",
        "",
        "| | |",
        "|---|---:|",
        f"| Products | {n['products']:,} |",
        f"| Checked | {n['checked']:,} |",
        f"| Contradict themselves | {n['flagged']:,} |",
        f"| Of those, tagged by Open Food Facts | {n['tagged_by_off']:,} |",
        f"| Of those, with a nutrition photo | {n['flagged_with_photo']:,} |",
        f"| Pipeline time | {metrics['seconds']} s |",
        "",
        "| Check | Flagged | Tagged by Open Food Facts |",
        "|---|---:|---:|",
        *[f"| {c['title']} | {c['flagged']:,} | {c['tagged_by_off']:,} |" for c in n["checks"]],
        "",
        "| Country | Products | Checked | Flagged | Tagged by Open Food Facts |",
        "|---|---:|---:|---:|---:|",
        *[
            f"| {c['country']} | {c['products']:,} | {c['checked']:,} | {c['flagged']:,} "
            f"| {c['tagged_by_off']:,} |"
            for c in n["countries"]
        ],
        "",
        "| Expectation | Result | Detail |",
        "|---|---|---|",
        *[
            f"| {e['name']} | {'passed' if e['passed'] else 'FAILED'} | {e['detail']} |"
            for e in metrics["quality"]
        ],
    ]
    return lines


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--bronze", default="data/bronze/products.parquet")
    parser.add_argument("--out", type=Path, default=Path("data"))
    parser.add_argument(
        "--snapshot-date",
        type=date.fromisoformat,
        default=datetime.now(UTC).date(),
        help="Date of the Open Food Facts export (default: today, UTC)",
    )
    parser.add_argument("--min-products", type=int, default=100_000)
    args = parser.parse_args(argv)

    metrics = run(args.bronze, args.out, args.snapshot_date, args.min_products)
    metrics_path = args.out / "gold" / "metrics.json"
    metrics_path.parent.mkdir(parents=True, exist_ok=True)
    metrics_path.write_text(json.dumps(metrics, indent=1), encoding="utf-8")

    lines = summary_lines(metrics)
    print("\n".join(lines))
    write_step_summary(lines)
    return 0 if all(e["passed"] for e in metrics["quality"]) else 1


if __name__ == "__main__":
    raise SystemExit(main())
