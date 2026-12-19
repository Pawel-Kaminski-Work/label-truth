"""Data-quality expectations. A run that breaks one fails instead of publishing numbers."""

from dataclasses import asdict, dataclass

from pyspark.sql import DataFrame
from pyspark.sql import functions as F


@dataclass(frozen=True)
class Expectation:
    name: str
    passed: bool
    detail: str

    def as_dict(self) -> dict:
        return asdict(self)


def silver_expectations(bronze_rows: int, silver: DataFrame, min_products: int) -> list:
    stats = silver.agg(
        F.count("*").alias("rows"),
        F.count_distinct("code").alias("codes"),
        F.sum((F.col("code").isNull() | (F.trim("code") == "")).cast("int")).alias("blank"),
        F.sum((F.coalesce(F.size("countries"), F.lit(0)) == 0).cast("int")).alias("no_country"),
    ).first()
    rows, codes = stats["rows"], stats["codes"]
    blank, no_country = stats["blank"] or 0, stats["no_country"] or 0
    return [
        Expectation(
            "No rows lost between bronze and silver",
            rows == bronze_rows,
            f"{bronze_rows:,} in bronze, {rows:,} in silver",
        ),
        Expectation(
            "Every product code is unique", codes == rows, f"{codes:,} codes, {rows:,} rows"
        ),
        Expectation("No product code is blank", blank == 0, f"{blank:,} blank"),
        Expectation(
            "Every product is sold in a tracked country",
            no_country == 0,
            f"{no_country:,} without one",
        ),
        Expectation(
            f"At least {min_products:,} products",
            rows >= min_products,
            f"{rows:,} products",
        ),
    ]


def number_expectations(numbers: dict) -> list:
    """Guards against a broken check: shares far outside what the data has ever shown."""
    products, checked, flagged = numbers["products"], numbers["checked"], numbers["flagged"]
    checked_share = checked / products if products else 0.0
    flagged_share = flagged / checked if checked else 1.0
    return [
        Expectation(
            "Between 20% and 90% of products can be checked",
            0.2 <= checked_share <= 0.9,
            f"{checked_share:.1%} checked",
        ),
        Expectation(
            "Fewer than 10% of checked products are flagged",
            flagged_share < 0.1,
            f"{flagged_share:.1%} flagged",
        ),
    ]
