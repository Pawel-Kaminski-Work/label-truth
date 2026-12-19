import json
from pathlib import Path

import duckdb
import pytest

from label_truth.ingest import snapshot


def _write_source(path: Path) -> None:
    """Write a tiny Parquet file with the bronze columns plus ``obsolete``."""
    other = ", ".join(
        f"NULL AS {name}" for name in snapshot.COLUMNS if name not in ("code", "countries_tags")
    )
    duckdb.sql(
        f"""
        COPY (
            SELECT code, countries_tags, obsolete, {other}
            FROM (VALUES
                ('001', ['en:poland'], false),
                ('002', ['en:germany', 'en:france'], false),
                ('003', ['en:netherlands'], NULL),
                ('004', ['en:france'], false),
                ('005', ['en:poland'], true)
            ) AS t(code, countries_tags, obsolete)
        ) TO '{path.as_posix()}' (FORMAT parquet)
        """
    )


def test_country_tags_maps_names_to_open_food_facts_tags():
    assert snapshot.country_tags(["Poland", " germany ", ""]) == ["en:poland", "en:germany"]


@pytest.mark.parametrize("bad", ["pl'; DROP TABLE x", "poland1", "en:poland"])
def test_country_tags_rejects_invalid_names(bad):
    with pytest.raises(ValueError):
        snapshot.country_tags([bad])


def test_country_tags_requires_a_country():
    with pytest.raises(ValueError):
        snapshot.country_tags(["", " "])


def test_snapshot_keeps_selected_countries_and_drops_obsolete_products(tmp_path):
    source = tmp_path / "source.parquet"
    out = tmp_path / "bronze" / "products.parquet"
    _write_source(source)

    counts = snapshot.take_snapshot(str(source), ["poland", "netherlands"], out, threads=1)

    codes = sorted(row[0] for row in duckdb.sql(f"SELECT code FROM '{out.as_posix()}'").fetchall())
    assert codes == ["001", "003"]
    assert counts == {"total": 2, "en:poland": 1, "en:netherlands": 1}


def test_snapshot_writes_only_bronze_columns(tmp_path):
    source = tmp_path / "source.parquet"
    out = tmp_path / "products.parquet"
    _write_source(source)

    snapshot.take_snapshot(str(source), ["germany"], out, threads=1)

    columns = [
        row[0] for row in duckdb.sql(f"DESCRIBE SELECT * FROM '{out.as_posix()}'").fetchall()
    ]
    assert columns == list(snapshot.COLUMNS)


def test_main_records_where_the_snapshot_came_from(tmp_path):
    source = tmp_path / "source.parquet"
    out = tmp_path / "bronze" / "products.parquet"
    _write_source(source)

    assert snapshot.main(["--source", str(source), "--countries", "poland", "--out", str(out)]) == 0

    about = json.loads(out.with_suffix(".json").read_text(encoding="utf-8"))
    assert about["source"] == str(source)
    assert about["revision"] is None and about["exported_at"] is None
    assert about["products"] == {"total": 1, "en:poland": 1}
