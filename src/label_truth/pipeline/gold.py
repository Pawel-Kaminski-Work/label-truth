"""Gold: which entries contradict themselves, and the numbers of the day.

A product is checked when its entry has energy, fat, carbohydrate and protein. Drinks
with alcohol are left out, because alcohol adds energy that the checks do not count.

Every check is compared only with the Open Food Facts quality tag for the same problem,
so "tagged by Open Food Facts" means that Open Food Facts already reports that same
contradiction. Kilojoules are not compared with kilocalories: some kJ values in the
export are calculated by Open Food Facts rather than entered.
"""

from collections.abc import Callable
from dataclasses import dataclass
from functools import reduce
from operator import and_, or_

from pyspark.sql import Column, DataFrame
from pyspark.sql import functions as F


def zero_if_null(name: str) -> Column:
    return F.coalesce(F.col(name), F.lit(0.0))


def kcal_entered() -> Column:
    """Energy as entered, in kcal; from kJ when only kJ was entered."""
    return F.coalesce(F.col("energy_kcal"), F.col("energy_kj") / F.lit(4.184))


def kcal_from_nutrients() -> Column:
    """Energy from the EU conversion factors (Regulation 1169/2011, Annex XIV)."""
    polyols = zero_if_null("polyols")
    return (
        4 * (F.col("carbohydrates") - polyols)
        + 2.4 * polyols
        + 4 * F.col("proteins")
        + 9 * F.col("fat")
        + 2 * zero_if_null("fiber")
    )


def grams_total() -> Column:
    """Grams per 100 g, rounded to a milligram so that entries adding up to exactly
    105 g are not flagged by floating-point noise."""
    total = (
        F.col("fat")
        + F.col("carbohydrates")
        + F.col("proteins")
        + zero_if_null("salt")
        + zero_if_null("fiber")
    )
    return F.round(total, 3)


@dataclass(frozen=True)
class Check:
    id: str
    title: str
    fails: Callable[[], Column]
    value: Callable[[], Column]
    expected: Callable[[], Column]
    off_tags: tuple[str, ...]  # LIKE patterns of the Open Food Facts tag for the same problem


CHECKS = (
    Check(
        id="energy",
        title="Energy does not match fat, carbohydrate and protein",
        # 30% tolerance with a 5 kcal margin.
        fails=lambda: (
            (kcal_entered() < (kcal_from_nutrients() - 5) * 0.7)
            | (kcal_entered() > (kcal_from_nutrients() + 5) * 1.3)
        ),
        value=kcal_entered,
        expected=kcal_from_nutrients,
        off_tags=("%energy-value-in-k%-does-not-match-value-computed-from-other-nutrients",),
    ),
    Check(
        id="total_over_105",
        title="Nutrients add up to more than 105 g per 100 g",
        fails=lambda: grams_total() > 105,
        value=grams_total,
        expected=lambda: F.lit(105.0),
        off_tags=("%value-total-over-%",),
    ),
    Check(
        id="sugars_over_carbohydrates",
        title="Sugars exceed carbohydrate",
        fails=lambda: F.col("sugars") > F.col("carbohydrates") + 0.5,
        value=lambda: F.col("sugars"),
        expected=lambda: F.col("carbohydrates"),
        off_tags=(
            "%sugars-greater-than-carbohydrates",
            "%sugars-plus-starch-greater-than-carbohydrates",
        ),
    ),
    Check(
        id="saturated_over_fat",
        title="Saturated fat exceeds fat",
        fails=lambda: F.col("saturated_fat") > F.col("fat") + 0.5,
        value=lambda: F.col("saturated_fat"),
        expected=lambda: F.col("fat"),
        off_tags=("%saturated-fat-greater-than-fat",),
    ),
)


def tagged_by_off(patterns: tuple[str, ...]) -> Column:
    def matches(tag: Column) -> Column:
        return reduce(or_, [tag.like(p) for p in patterns])

    return F.exists("off_error_tags", matches)


def checked_products(silver: DataFrame) -> DataFrame:
    """Every checked product, with one fails_/off_ column pair per check."""
    complete = reduce(
        and_,
        [
            F.col("fat").isNotNull(),
            F.col("carbohydrates").isNotNull(),
            F.col("proteins").isNotNull(),
            F.coalesce("energy_kcal", "energy_kj").isNotNull(),
            zero_if_null("alcohol") < 0.5,
        ],
    )
    per_check = []
    for check in CHECKS:
        per_check.append(F.coalesce(check.fails(), F.lit(False)).alias(f"fails_{check.id}"))
        per_check.append(tagged_by_off(check.off_tags).alias(f"off_{check.id}"))
    checked = silver.where(complete).select("*", *per_check)
    fails = [F.col(f"fails_{c.id}") for c in CHECKS]
    tagged = [F.col(f"fails_{c.id}") & F.col(f"off_{c.id}") for c in CHECKS]
    return checked.withColumns(
        {
            "flagged": reduce(or_, fails),
            "tagged_by_off": reduce(or_, tagged),
            "has_nutrition_photo": F.col("nutrition_image_key").isNotNull(),
        }
    )


def findings(checked: DataFrame) -> DataFrame:
    """One row per contradiction: product, check, the entered value and what it should be."""
    parts = [
        checked.where(F.col(f"fails_{c.id}")).select(
            "code",
            "snapshot_date",
            F.lit(c.id).alias("check"),
            c.value().alias("value"),
            c.expected().alias("expected"),
            F.col(f"off_{c.id}").alias("tagged_by_off"),
            "has_nutrition_photo",
            "countries",
        )
        for c in CHECKS
    ]
    return reduce(DataFrame.unionByName, parts)


def _count_if(condition: Column) -> Column:
    return F.coalesce(F.sum(condition.cast("int")), F.lit(0))


def daily_numbers(silver: DataFrame, checked: DataFrame) -> dict:
    """The day's totals, per check and per country, as plain Python values."""
    flagged, tagged = F.col("flagged"), F.col("tagged_by_off")
    totals = checked.agg(
        F.count("*").alias("checked"),
        _count_if(flagged).alias("flagged"),
        _count_if(tagged).alias("tagged_by_off"),
        _count_if(flagged & F.col("has_nutrition_photo")).alias("flagged_with_photo"),
        *[_count_if(F.col(f"fails_{c.id}")).alias(f"{c.id}__flagged") for c in CHECKS],
        *[
            _count_if(F.col(f"fails_{c.id}") & F.col(f"off_{c.id}")).alias(f"{c.id}__tagged")
            for c in CHECKS
        ],
    ).first()

    products = silver.select(F.explode("countries").alias("country")).groupBy("country").count()
    by_country = (
        checked.select(F.explode("countries").alias("country"), flagged, tagged)
        .groupBy("country")
        .agg(
            F.count("*").alias("checked"),
            _count_if(flagged).alias("flagged"),
            _count_if(tagged).alias("tagged_by_off"),
        )
        .join(products, "country", "right")
        .orderBy("country")
        .collect()
    )

    return {
        "products": silver.count(),
        "checked": totals["checked"],
        "flagged": totals["flagged"],
        "tagged_by_off": totals["tagged_by_off"],
        "flagged_with_photo": totals["flagged_with_photo"],
        "checks": [
            {
                "id": c.id,
                "title": c.title,
                "flagged": totals[f"{c.id}__flagged"],
                "tagged_by_off": totals[f"{c.id}__tagged"],
            }
            for c in CHECKS
        ],
        "countries": [
            {
                "country": r["country"],
                "products": r["count"],
                "checked": r["checked"] or 0,
                "flagged": r["flagged"] or 0,
                "tagged_by_off": r["tagged_by_off"] or 0,
            }
            for r in by_country
        ],
    }


EXAMPLE_COLUMNS = (
    "code",
    "product_name",
    "brands",
    "countries",
    "energy_kcal",
    "fat",
    "saturated_fat",
    "carbohydrates",
    "sugars",
    "fiber",
    "proteins",
    "salt",
)


def example_entries(products: DataFrame, found: DataFrame, codes: list[str]) -> list[dict]:
    """The current entry and its contradictions for each hand-picked example product.

    An example that the checks no longer flag keeps its entry with no findings: it has
    been corrected in Open Food Facts since it was picked.
    """
    wanted = F.col("code").isin(codes)
    entries = {
        r["code"]: r.asDict() for r in products.where(wanted).select(*EXAMPLE_COLUMNS).collect()
    }
    order = [c.id for c in CHECKS]
    found_rows = sorted(
        found.where(wanted).select("code", "check", "value", "expected", "tagged_by_off").collect(),
        key=lambda r: order.index(r["check"]),
    )
    for entry in entries.values():
        entry["findings"] = []
    for r in found_rows:
        entries[r["code"]]["findings"].append(
            {k: r[k] for k in ("check", "value", "expected", "tagged_by_off")}
        )
    return [entries[c] for c in codes if c in entries]
