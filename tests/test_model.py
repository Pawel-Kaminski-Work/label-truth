import json
import os

import pytest

if not os.environ.get("REQUIRE_ML"):
    pytest.importorskip("sklearn")

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from label_truth.model import implausible, sample  # noqa: E402

VALUES = ("kcal", "fat", "saturated_fat", "carbohydrates", "sugars", "proteins", "salt", "fiber")


def products(n=600, seed=1):
    """Two kinds of product with typical values, and one butter without saturated fat."""
    rng = np.random.default_rng(seed)
    half = n // 2
    chocolate = {
        "kcal": 540,
        "fat": 31,
        "saturated_fat": 19,
        "carbohydrates": 57,
        "sugars": 50,
        "proteins": 6,
        "salt": 0.1,
        "fiber": 3,
    }
    butter = {
        "kcal": 740,
        "fat": 82,
        "saturated_fat": 54,
        "carbohydrates": 0.6,
        "sugars": 0.6,
        "proteins": 0.7,
        "salt": 0.02,
        "fiber": 0,
    }
    rows = []
    for i in range(n):
        base = chocolate if i < half else butter
        row = {k: v * rng.uniform(0.9, 1.1) for k, v in base.items()}
        row.update(
            code=f"{i:05d}",
            compared_to_category="en:chocolates" if i < half else "en:butters",
            categories_tags=["en:sweets"],
            food_groups_tags=["en:sugary-snacks"] if i < half else ["en:fats"],
        )
        rows.append(row)
    rows[-1]["saturated_fat"] = 0.0
    return pd.DataFrame(rows)


def test_categories_prefer_off_comparison_then_own_tags_then_food_group():
    frame = pd.DataFrame(
        {
            "compared_to_category": ["en:a", "en:rare", None, None, None, None],
            "categories_tags": [
                [],
                ["en:wide", "en:narrow"],
                ["en:wide", "en:narrow"],
                [],
                None,
                ["en:wide"],
            ],
            "food_groups_tags": [[], [], [], ["en:fats", "en:butter"], None, []],
        }
    )
    got = implausible.categories(frame, min_products=1)
    assert list(got) == ["en:a", "en:rare", "en:narrow", "group:en:butter", None, "en:wide"]
    # A category needs enough products to have a median worth comparing with.
    got = implausible.categories(frame, min_products=2)
    assert list(got) == [None, "en:narrow", "en:narrow", None, None, "en:wide"]


def test_both_methods_rank_the_butter_without_saturated_fat_among_the_first():
    frame = products()
    butter = len(frame) - 1
    category = implausible.categories(frame)
    median = implausible.median_scores(frame, category)
    model = implausible.model_scores(frame, category, folds=3)
    # Every value has its own most extreme product, so up to seven share the top score.
    assert implausible.top(median["median_score"], 7)[butter]
    assert median.loc[butter, "median_value"] == "saturated_fat"
    assert implausible.top(model["model_score"], 7)[butter]
    assert model.loc[butter, "model_value"] == "saturated_fat"
    assert model.loc[butter, "model_saturated_fat"] > 30


def test_top_keeps_exactly_k_even_with_ties():
    score = pd.Series([0.5, 0.9, 0.9, 0.1])
    assert list(implausible.top(score, 2)) == [False, True, True, False]
    assert implausible.top(score, 1).sum() == 1


def test_draw_is_reproducible_and_needs_a_photo():
    frame = pd.DataFrame(
        {
            "code": [f"{i:03d}" for i in range(40)],
            "img_key": ["nutrition_de" if i % 2 else None for i in range(40)],
        }
    )
    members = {"a": pd.Series([True] * 40), "b": pd.Series([i < 10 for i in range(40)])}
    first = sample.draw(frame, members, {"a": 5, "b": 9}, seed=7)
    assert first == sample.draw(frame, members, {"a": 5, "b": 9}, seed=7)
    assert len(first["a"]) == 5
    # Each list has its own random stream: a change to one size leaves the others alone.
    assert sample.draw(frame, members, {"a": 5, "b": 2}, seed=7)["a"] == first["a"]
    # List b has only 5 products with a photo, so it gives what it has.
    assert first["b"] == ["001", "003", "005", "007", "009"]


def test_review_items_hide_the_lists(tmp_path):
    frame = pd.DataFrame(
        {
            "code": ["4027400148008", "123"],
            "name": ["Curry", None],
            "brands": ["Hela", None],
            "img_key": ["nutrition_de", "nutrition_pl"],
            "img_rev": [10, 3],
            **{n: [1.0, np.nan] for n in sample.SHOWN},
        }
    )
    items = sample.review_items(frame, ["123", "4027400148008"], seed=1)
    text = json.dumps(items)
    for word in ("rules", "model", "median", "tagged", "score"):
        assert word not in text
    curry = next(i for i in items if i["code"] == "4027400148008")
    assert curry["photo_url"].endswith("/402/740/014/8008/nutrition_de.10.full.jpg")
    assert next(i for i in items if i["code"] == "123")["values"]["fat"] is None


def test_frame_flags_exactly_what_the_spark_checks_flag(spark, tmp_path):
    """The comparison is fair only if the rules here are the ones the page counts."""
    import test_pipeline as fixture
    from pyspark.sql import functions as F

    from label_truth.model.frame import checked_frame
    from label_truth.pipeline import gold, silver

    bronze = spark.createDataFrame(fixture.PRODUCTS, fixture.BRONZE_SCHEMA).withColumns(
        {
            "compared_to_category": F.lit(None).cast("string"),
            "food_groups_tags": F.lit(None).cast("array<string>"),
        }
    )
    bronze.coalesce(1).write.parquet(str(tmp_path / "bronze"))
    frame = checked_frame(tmp_path / "bronze" / "*.parquet")

    checked = gold.checked_products(silver.build_silver(bronze, fixture.DAY))
    expected = {r.code: (r.flagged, r.tagged_by_off) for r in checked.collect()}
    got = {
        code: (bool(flag), bool(tagged))
        for code, flag, tagged in zip(frame.code, frame.rule_flag, frame.rule_tagged, strict=True)
    }
    assert got == expected
    assert got["edge"] == (False, False)
