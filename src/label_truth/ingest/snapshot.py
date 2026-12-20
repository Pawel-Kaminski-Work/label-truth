"""Take a filtered snapshot of the Open Food Facts product database.

The full export is a single Parquet file of about 8 GB, refreshed daily. This module
downloads it to a temporary directory, keeps only the columns the pipeline needs and
only the products sold in the selected countries, and writes the result to a local
Parquet file: the bronze layer. Beside it, a small JSON file records which revision of
the export was taken and when Open Food Facts published it; the pipeline dates its
results by that, not by the day it happens to run.

Reading the file over HTTP in byte ranges was tried and rejected: the file is split
into almost 5,000 small row groups, so even a single column takes thousands of
requests, while a full download takes well under a minute on a GitHub-hosted runner.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import tempfile
import time
import urllib.request
from collections.abc import Iterable
from datetime import UTC, datetime
from pathlib import Path

import duckdb

from label_truth import __version__
from label_truth.report import write_step_summary

DATASET = "openfoodfacts/product-database"
SOURCE_URL = f"https://huggingface.co/datasets/{DATASET}/resolve/main/food.parquet"
REVISION_API = f"https://huggingface.co/api/datasets/{DATASET}/revision/main"

USER_AGENT = f"label-truth/{__version__} (+https://github.com/Pawel-Kaminski-Work/label-truth)"

COLUMNS = (
    "code",
    "product_name",
    "brands",
    "lang",
    "quantity",
    "categories_tags",
    # The category Open Food Facts itself compares the product with, and its food groups.
    "compared_to_category",
    "food_groups_tags",
    "countries_tags",
    "nutrition_data_per",
    "no_nutrition_data",
    "nutriments",
    "images",
    "data_quality_errors_tags",
    "data_quality_warnings_tags",
    "popularity_key",
    "rev",
    "last_modified_t",
)

DEFAULT_COUNTRIES = ("poland", "germany", "netherlands")

_COUNTRY_NAME = re.compile(r"^[a-z][a-z-]*$")


def country_tags(countries: Iterable[str]) -> list[str]:
    """Map country names such as ``poland`` to Open Food Facts tags such as ``en:poland``."""
    tags = []
    for name in countries:
        name = name.strip().lower()
        if not name:
            continue
        if not _COUNTRY_NAME.match(name):
            raise ValueError(f"invalid country name: {name!r}")
        tags.append(f"en:{name}")
    if not tags:
        raise ValueError("at least one country is required")
    return tags


def _quote(text: str) -> str:
    """Quote a string literal for DuckDB SQL."""
    return "'" + text.replace("'", "''") + "'"


def snapshot_sql(source: str, countries: Iterable[str]) -> str:
    """Build the query that selects the bronze columns for the given countries."""
    tags = ", ".join(_quote(tag) for tag in country_tags(countries))
    return (
        f"SELECT {', '.join(COLUMNS)} "
        f"FROM read_parquet({_quote(source)}) "
        f"WHERE list_has_any(countries_tags, [{tags}]) "
        "AND NOT coalesce(obsolete, false)"
    )


def download(url: str, directory: Path) -> Path:
    """Stream ``url`` to a file in ``directory`` and return its path."""
    target = directory / Path(url.split("?", 1)[0]).name
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request) as response, target.open("wb") as out:
        shutil.copyfileobj(response, out, length=8 * 1024 * 1024)
    return target


def latest_revision() -> tuple[str, str]:
    """The commit of the newest export and the time it was published (ISO 8601, UTC)."""
    request = urllib.request.Request(REVISION_API, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=60) as response:
        info = json.load(response)
    return info["sha"], info["lastModified"]


def pinned_url(revision: str) -> str:
    """The export at one revision, so the file cannot change between lookup and download."""
    return f"https://huggingface.co/datasets/{DATASET}/resolve/{revision}/food.parquet"


def take_snapshot(source: str, countries: Iterable[str], out: Path, threads: int = 16) -> dict:
    """Write the bronze snapshot to ``out`` and return row counts per country."""
    countries = list(countries)
    out.parent.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect()
    con.execute(f"SET threads = {int(threads)}")
    con.execute("SET preserve_insertion_order = false")
    query = snapshot_sql(source, countries)
    target = _quote(str(out))
    con.execute(f"COPY ({query}) TO {target} (FORMAT parquet, COMPRESSION zstd)")

    def count(where: str = "TRUE") -> int:
        sql = f"SELECT count(*) FROM read_parquet({target}) WHERE {where}"
        return con.execute(sql).fetchall()[0][0]

    counts = {"total": count()}
    for tag in country_tags(countries):
        counts[tag] = count(f"list_contains(countries_tags, {_quote(tag)})")
    con.close()
    return counts


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n", 1)[0])
    parser.add_argument(
        "--source", help="Parquet file path or URL (default: the newest Open Food Facts export)"
    )
    parser.add_argument(
        "--countries",
        default=",".join(DEFAULT_COUNTRIES),
        help="comma-separated country names, as used by Open Food Facts",
    )
    parser.add_argument("--out", type=Path, default=Path("data/bronze/products.parquet"))
    parser.add_argument("--threads", type=int, default=16)
    args = parser.parse_args(argv)
    countries = args.countries.split(",")

    started = time.monotonic()
    workdir = None
    revision = exported_at = None
    source = args.source
    if source is None:
        revision, exported_at = latest_revision()
        source = pinned_url(revision)
    origin = source
    try:
        if source.startswith(("http://", "https://")):
            workdir = Path(tempfile.mkdtemp())
            source = str(download(source, workdir))
        downloaded = time.monotonic()
        counts = take_snapshot(source, countries, args.out, threads=args.threads)
    finally:
        if workdir is not None:
            shutil.rmtree(workdir, ignore_errors=True)
    finished = time.monotonic()

    size_mb = args.out.stat().st_size / 1e6
    about = {
        "source": origin,
        "revision": revision,
        "exported_at": exported_at,
        "taken_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "products": counts,
    }
    args.out.with_suffix(".json").write_text(json.dumps(about, indent=1), encoding="utf-8")
    lines = [
        "### Bronze snapshot",
        "",
        "| Measure | Value |",
        "|---|---|",
        f"| export published | {exported_at or 'unknown'} |",
        *(f"| products: {key} | {value:,} |" for key, value in counts.items()),
        f"| output size | {size_mb:,.1f} MB |",
        f"| download time | {downloaded - started:,.0f} s |",
        f"| total time | {finished - started:,.0f} s |",
    ]
    print("\n".join(lines))
    write_step_summary(lines)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
