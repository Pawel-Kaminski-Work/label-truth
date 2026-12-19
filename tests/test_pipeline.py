import json
import os
from datetime import date

import pytest

if not os.environ.get("REQUIRE_SPARK"):
    pytest.importorskip("pyspark")

from label_truth.pipeline import gold, quality, run, silver  # noqa: E402

# The bronze columns silver reads, with the nested shapes of the Open Food Facts export.
BRONZE_SCHEMA = (
    "code string, product_name array<struct<lang:string,text:string>>, brands string, "
    "lang string, quantity string, categories_tags array<string>, countries_tags array<string>, "
    "nutrition_data_per string, no_nutrition_data boolean, "
    "nutriments array<struct<name:string,`100g`:float>>, "
    "images array<struct<key:string,rev:int>>, data_quality_errors_tags array<string>, "
    "popularity_key bigint, rev int, last_modified_t bigint"
)
DAY = date(2026, 12, 19)


def product(code, nutrients, countries=("en:poland",), errors=None, images=(), lang="pl", names=()):
    return (
        code,
        list(names) or [("main", f"Product {code}")],
        "Brand",
        lang,
        "100 g",
        [],
        list(countries),
        "100g",
        False,
        [(name, float(value)) for name, value in nutrients.items()],
        list(images),
        errors,
        1,
        1,
        1_766_150_000,
    )


def macros(kcal, fat, carbs, proteins, **more):
    return {"energy-kcal": kcal, "fat": fat, "carbohydrates": carbs, "proteins": proteins, **more}


ENERGY_TAG = "en:nutrition-packaging-as-sold-100g-energy-value-in-kcal-does-not-match-value-computed-from-other-nutrients"  # noqa: E501
SALT_TAG = "en:nutrition-packaging-as-sold-100g-salt-does-not-match-sodium"

PRODUCTS = [
    # Consistent: 4 * 50 + 4 * 10 + 9 * 10 = 330 kcal.
    product("ok", macros(330, 10, 50, 10)),
    # kJ typed into the kcal field; Open Food Facts reports the same problem.
    product("kj", macros(568, 0.3, 31.3, 0.7), countries=("en:germany",), errors=[ENERGY_TAG]),
    # Sugars above carbohydrate; Open Food Facts reports only an unrelated salt problem.
    product("sugar", macros(97, 0.5, 21, 1.4, sugars=23), errors=[SALT_TAG]),
    # 60 + 40 + 10 = 110 g in 100 g; the energy itself matches.
    product("total", macros(740, 60, 40, 10), countries=("en:netherlands",)),
    product("satfat", macros(285, 5, 50, 10, **{"saturated-fat": 7})),
    # Exactly 105 g once the 32-bit floats of the export are read as entered.
    product("edge", macros(420, 0.1, 60.7, 44.2)),
    # Not checked: alcohol adds energy, and an entry without protein is incomplete.
    product("alcohol", macros(500, 0, 1, 0, alcohol=12)),
    product("partial", {"energy-kcal": 100, "fat": 1, "carbohydrates": 20}),
]


@pytest.fixture
def bronze(spark):
    return spark.createDataFrame(PRODUCTS, BRONZE_SCHEMA)


def test_silver_flattens_nutrients_names_countries_and_photo(spark):
    row = product(
        "p",
        {"fat": 1.5, "energy-kcal": 99},
        countries=("en:poland", "en:france", "en:germany"),
        images=[("1", None), ("nutrition_en", 3), ("nutrition_pl", 5)],
        names=[("en", "English name"), ("pl", "Polish name")],
    )
    out = silver.build_silver(spark.createDataFrame([row], BRONZE_SCHEMA), DAY).first()
    assert out["product_name"] == "Polish name"
    assert out["countries"] == ["DE", "PL"]
    assert (out["nutrition_image_key"], out["nutrition_image_rev"]) == ("nutrition_pl", 5)
    assert out["fat"] == 1.5
    assert out["proteins"] is None
    assert out["off_error_tags"] == []
    assert out["snapshot_date"] == DAY


def test_silver_prefers_the_main_name(spark):
    row = product("p", {}, names=[("pl", "Polish name"), ("main", "Main name")])
    out = silver.build_silver(spark.createDataFrame([row], BRONZE_SCHEMA), DAY).first()
    assert out["product_name"] == "Main name"


def test_checks_find_each_contradiction_and_match_only_the_same_off_tag(bronze):
    checked = gold.checked_products(silver.build_silver(bronze, DAY))
    found = {(r["code"], r["check"]): r for r in gold.findings(checked).collect()}

    assert set(found) == {
        ("kj", "energy"),
        ("sugar", "sugars_over_carbohydrates"),
        ("total", "total_over_105"),
        ("satfat", "saturated_over_fat"),
    }
    assert found[("kj", "energy")]["value"] == pytest.approx(568)
    assert found[("kj", "energy")]["expected"] == pytest.approx(4 * 31.3 + 4 * 0.7 + 9 * 0.3)
    assert found[("kj", "energy")]["tagged_by_off"] is True
    assert found[("sugar", "sugars_over_carbohydrates")]["tagged_by_off"] is False
    assert {r["code"] for r in checked.collect()} == {
        "ok",
        "kj",
        "sugar",
        "total",
        "satfat",
        "edge",
    }


def test_daily_numbers(bronze):
    products = silver.build_silver(bronze, DAY)
    numbers = gold.daily_numbers(products, gold.checked_products(products))

    assert numbers["products"] == 8
    assert numbers["checked"] == 6
    assert numbers["flagged"] == 4
    assert numbers["tagged_by_off"] == 1
    by_check = {c["id"]: (c["flagged"], c["tagged_by_off"]) for c in numbers["checks"]}
    assert by_check == {
        "energy": (1, 1),
        "total_over_105": (1, 0),
        "sugars_over_carbohydrates": (1, 0),
        "saturated_over_fat": (1, 0),
    }
    assert numbers["countries"] == [
        {"country": "DE", "products": 1, "checked": 1, "flagged": 1, "tagged_by_off": 1},
        {"country": "NL", "products": 1, "checked": 1, "flagged": 1, "tagged_by_off": 0},
        {"country": "PL", "products": 6, "checked": 4, "flagged": 2, "tagged_by_off": 0},
    ]


def test_expectations_catch_duplicate_codes_and_lost_rows(spark):
    rows = [product("dup", macros(330, 10, 50, 10)), product("dup", macros(330, 10, 50, 10))]
    products = silver.build_silver(spark.createDataFrame(rows, BRONZE_SCHEMA), DAY)
    results = {e.name: e.passed for e in quality.silver_expectations(3, products, 1)}
    assert results["Every product code is unique"] is False
    assert results["No rows lost between bronze and silver"] is False
    assert results["No product code is blank"] is True


def test_run_writes_layers_and_metrics(spark, bronze, tmp_path):
    bronze_path = str(tmp_path / "bronze.parquet")
    bronze.write.parquet(bronze_path)

    status = run.main(
        ["--bronze", bronze_path, "--out", str(tmp_path), "--snapshot-date", "2026-12-19"]
        + ["--min-products", "1"]
    )

    metrics = json.loads((tmp_path / "gold" / "metrics.json").read_text(encoding="utf-8"))
    assert metrics["snapshot_date"] == "2026-12-19"
    assert metrics["numbers"]["flagged"] == 4
    assert spark.read.parquet(str(tmp_path / "gold" / "findings")).count() == 4
    # Four of five checked products flagged breaks the 10% guard, so the run fails.
    assert status == 1
    failed = [e["name"] for e in metrics["quality"] if not e["passed"]]
    assert failed == ["Fewer than 10% of checked products are flagged"]
