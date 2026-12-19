"""Silver: one clean row per product, with the nutrients per 100 g as plain columns.

Bronze keeps the Open Food Facts shapes (a list of nutrients, a list of images, a list
of names per language). Silver flattens the parts the checks and the page need and
keeps everything else out, so later layers never parse nested lists again.
"""

from datetime import date

from pyspark.sql import Column, DataFrame
from pyspark.sql import functions as F

# Silver column -> Open Food Facts nutrient name.
NUTRIENTS = {
    "energy_kcal": "energy-kcal",
    "energy_kj": "energy-kj",
    "fat": "fat",
    "saturated_fat": "saturated-fat",
    "carbohydrates": "carbohydrates",
    "sugars": "sugars",
    "fiber": "fiber",
    "proteins": "proteins",
    "salt": "salt",
    "alcohol": "alcohol",
    "polyols": "polyols",
}

# Open Food Facts country tag -> ISO 3166 code, for the countries this project tracks.
COUNTRIES = {"en:poland": "PL", "en:germany": "DE", "en:netherlands": "NL"}


def per_100g(name: str) -> Column:
    """The per-100 g value of one nutrient, or null when the entry does not have it."""
    match = F.filter("nutriments", lambda n: n["name"] == F.lit(name))
    # The export stores 32-bit floats. Going through their shortest decimal text keeps an
    # entered 0.3 as 0.3, where a direct cast to double would give 0.30000001192092896.
    return F.get(match, 0)["100g"].cast("string").cast("double")


def product_name() -> Column:
    """The main name, else the name in the product's own language, else any name."""

    def first(condition) -> Column:
        return F.get(F.filter("product_name", condition), 0)["text"]

    return F.coalesce(
        first(lambda n: n["lang"] == F.lit("main")),
        first(lambda n: n["lang"] == F.col("lang")),
        F.get(F.col("product_name"), 0)["text"],
    )


def nutrition_image() -> Column:
    """The selected nutrition-table photo, preferring the product's own language."""
    selected = F.filter(
        "images", lambda i: i["key"].startswith("nutrition_") & i["rev"].isNotNull()
    )
    own_language = F.filter(
        selected, lambda i: i["key"] == F.concat(F.lit("nutrition_"), F.col("lang"))
    )
    return F.coalesce(F.get(own_language, 0), F.get(selected, 0))


def tracked_countries() -> Column:
    """ISO codes of the tracked countries the product is sold in, in a fixed order."""
    to_iso = F.create_map(*[F.lit(x) for pair in COUNTRIES.items() for x in pair])
    kept = F.filter("countries_tags", lambda t: t.isin(list(COUNTRIES)))
    return F.array_sort(F.transform(kept, lambda t: to_iso[t]))


def build_silver(bronze: DataFrame, snapshot_date: date) -> DataFrame:
    image = nutrition_image()
    return bronze.select(
        F.col("code"),
        F.lit(snapshot_date).alias("snapshot_date"),
        product_name().alias("product_name"),
        F.col("brands"),
        F.col("lang"),
        F.col("quantity"),
        F.col("categories_tags"),
        tracked_countries().alias("countries"),
        *[per_100g(off_name).alias(column) for column, off_name in NUTRIENTS.items()],
        F.col("nutrition_data_per"),
        F.col("no_nutrition_data"),
        image["key"].alias("nutrition_image_key"),
        image["rev"].alias("nutrition_image_rev"),
        F.coalesce("data_quality_errors_tags", F.array().cast("array<string>")).alias(
            "off_error_tags"
        ),
        F.col("popularity_key"),
        F.col("rev").alias("off_revision"),
        F.timestamp_seconds("last_modified_t").alias("last_modified"),
    )
