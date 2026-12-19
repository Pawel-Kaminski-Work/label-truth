"""Take a filtered snapshot of the Open Food Facts product database.

The full export is a single Parquet file of about 8 GB. This module keeps only the
columns the pipeline needs and only the products sold in the selected countries,
and writes the result to a local Parquet file: the bronze layer.

Two read methods are supported:

* ``remote`` reads the file over HTTP and fetches only the needed byte ranges;
* ``download`` copies the whole file to a temporary directory first.

Which one is faster depends on the network, so both are kept and timed.
"""

from __future__ import annotations

import argparse
import os
import re
import shutil
import tempfile
import time
import urllib.request
from collections.abc import Iterable
from pathlib import Path

import duckdb

from label_truth import __version__

SOURCE_URL = (
    "https://huggingface.co/datasets/openfoodfacts/product-database/resolve/main/food.parquet"
)

USER_AGENT = f"label-truth/{__version__} (+https://github.com/Pawel-Kaminski-Work/label-truth)"

COLUMNS = (
    "code",
    "product_name",
    "brands",
    "lang",
    "quantity",
    "categories_tags",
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


def take_snapshot(source: str, countries: Iterable[str], out: Path, threads: int = 16) -> dict:
    """Write the bronze snapshot to ``out`` and return row counts per country."""
    countries = list(countries)
    out.parent.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect()
    con.execute(f"SET threads = {int(threads)}")
    con.execute("SET preserve_insertion_order = false")
    if source.startswith(("http://", "https://")):
        con.execute("INSTALL httpfs")
        con.execute("LOAD httpfs")
        con.execute(f"SET custom_user_agent = {_quote(USER_AGENT)}")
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


def _write_step_summary(lines: list[str]) -> None:
    """Append a Markdown summary when running inside GitHub Actions."""
    path = os.environ.get("GITHUB_STEP_SUMMARY")
    if path:
        with open(path, "a", encoding="utf-8") as summary:
            summary.write("\n".join(lines) + "\n")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n", 1)[0])
    parser.add_argument("--source", default=SOURCE_URL, help="Parquet file path or URL")
    parser.add_argument(
        "--countries",
        default=",".join(DEFAULT_COUNTRIES),
        help="comma-separated country names, as used by Open Food Facts",
    )
    parser.add_argument("--out", type=Path, default=Path("data/bronze/products.parquet"))
    parser.add_argument("--method", choices=("remote", "download"), default="remote")
    parser.add_argument("--threads", type=int, default=16)
    args = parser.parse_args(argv)
    countries = args.countries.split(",")

    started = time.monotonic()
    workdir = None
    source = args.source
    try:
        if args.method == "download" and source.startswith(("http://", "https://")):
            workdir = Path(tempfile.mkdtemp())
            source = str(download(source, workdir))
        downloaded = time.monotonic()
        counts = take_snapshot(source, countries, args.out, threads=args.threads)
    finally:
        if workdir is not None:
            shutil.rmtree(workdir, ignore_errors=True)
    finished = time.monotonic()

    size_mb = args.out.stat().st_size / 1e6
    lines = [
        f"### Bronze snapshot ({args.method})",
        "",
        "| Measure | Value |",
        "|---|---|",
        *(f"| products: {key} | {value:,} |" for key, value in counts.items()),
        f"| output size | {size_mb:,.1f} MB |",
        f"| download time | {downloaded - started:,.0f} s |",
        f"| total time | {finished - started:,.0f} s |",
    ]
    print("\n".join(lines))
    _write_step_summary(lines)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
