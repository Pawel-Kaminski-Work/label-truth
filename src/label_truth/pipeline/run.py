"""Run the pipeline on one bronze snapshot: silver, gold and the numbers for the page.

    python -m label_truth.pipeline.run --bronze data/bronze/products.parquet --out data

Writes data/silver/products, data/gold/findings (Parquet), data/gold/metrics.json and
data/gold/history.json. With --examples, it also writes data/gold/examples.json: the
current entries of the hand-picked example products. With --state, it counts what changed
since the previous run and extends the history kept there (see label_truth.pipeline.state).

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
from label_truth.pipeline import gold, quality, silver, state
from label_truth.pipeline.spark import get_spark
from label_truth.report import write_step_summary

METRICS_SCHEMA = 1


def run(
    bronze_path: str,
    out: Path,
    snapshot_date: date,
    min_products: int,
    state_dir: Path | None = None,
    export: dict | None = None,
    example_codes: list[str] | None = None,
) -> tuple[dict, list[dict]]:
    spark = get_spark()
    started = time.perf_counter()

    bronze = spark.read.parquet(bronze_path)
    bronze_rows = bronze.count()

    silver_path = str(out / "silver" / "products")
    silver.build_silver(bronze, snapshot_date).write.mode("overwrite").parquet(silver_path)
    products = spark.read.parquet(silver_path)

    checked = gold.checked_products(products).cache()
    found = gold.findings(checked)
    found.write.mode("overwrite").parquet(str(out / "gold" / "findings"))
    examples = gold.example_entries(products, found, example_codes or [])
    numbers = gold.daily_numbers(products, checked)
    previous = state.previous_findings_archive(state_dir, snapshot_date) if state_dir else None
    since_previous = None
    if previous:
        previous_date, archive = previous
        earlier = spark.read.parquet(state.unpack_findings(archive))
        since_previous = state.changes(checked, earlier, previous_date)
    checked.unpersist()

    expectations = quality.silver_expectations(
        bronze_rows, products, min_products
    ) + quality.number_expectations(numbers)
    metrics = {
        "schema": METRICS_SCHEMA,
        "snapshot_date": snapshot_date.isoformat(),
        "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "source": {
            "name": "Open Food Facts",
            "url": SOURCE_URL,
            "revision": (export or {}).get("revision"),
            "exported_at": (export or {}).get("exported_at"),
            "licence": "Open Database License (ODbL) 1.0",
        },
        "numbers": numbers,
        "since_previous": since_previous,
        "quality": [e.as_dict() for e in expectations],
        "seconds": round(time.perf_counter() - started, 1),
    }
    return metrics, examples


def export_date(export: dict) -> date:
    """The UTC date Open Food Facts published the export, else today (local test files)."""
    published = export.get("exported_at")
    if published:
        return datetime.fromisoformat(published.replace("Z", "+00:00")).astimezone(UTC).date()
    return datetime.now(UTC).date()


def history_entry(metrics: dict) -> dict:
    n, since = metrics["numbers"], metrics["since_previous"] or {}
    return {
        "snapshot_date": metrics["snapshot_date"],
        **{k: n[k] for k in ("products", "checked", "flagged", "tagged_by_off")},
        "new": since.get("new"),
        "fixed": since.get("fixed"),
    }


def changes_line(since: dict | None) -> str:
    if not since:
        return "No earlier run to compare with."
    return (
        f"Since {since['previous_snapshot_date']}: {since['new']:,} newly flagged, "
        f"{since['fixed']:,} fixed, {since['no_longer_checked']:,} no longer checked."
    )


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
        changes_line(metrics["since_previous"]),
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
        help="Date of the Open Food Facts export (default: from the ingest record, else today)",
    )
    parser.add_argument("--min-products", type=int, default=100_000)
    parser.add_argument(
        "--state", type=Path, help="Folder with the state of earlier runs (may be empty)"
    )
    parser.add_argument(
        "--examples", type=Path, help="JSON list of hand-picked example products ('code' keys)"
    )
    args = parser.parse_args(argv)

    record = Path(args.bronze).with_suffix(".json")
    export = json.loads(record.read_text(encoding="utf-8")) if record.exists() else {}
    snapshot_date = args.snapshot_date or export_date(export)
    codes = []
    if args.examples:
        codes = [e["code"] for e in json.loads(args.examples.read_text(encoding="utf-8"))]
    metrics, examples = run(
        args.bronze, args.out, snapshot_date, args.min_products, args.state, export, codes
    )
    gold_dir = args.out / "gold"
    gold_dir.mkdir(parents=True, exist_ok=True)
    (gold_dir / "metrics.json").write_text(json.dumps(metrics, indent=1), encoding="utf-8")
    history = state.updated_history(args.state, history_entry(metrics))
    (gold_dir / "history.json").write_text(json.dumps(history, indent=1), encoding="utf-8")
    if args.examples:
        (gold_dir / "examples.json").write_text(json.dumps(examples, indent=1), encoding="utf-8")

    lines = summary_lines(metrics)
    print("\n".join(lines))
    write_step_summary(lines)
    return 0 if all(e["passed"] for e in metrics["quality"]) else 1


if __name__ == "__main__":
    raise SystemExit(main())
