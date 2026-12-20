"""The checked products of one bronze snapshot, as a pandas frame, read with DuckDB.

The definitions are the Spark pipeline's, so the stage 1 rules here flag exactly the
entries the page counts: values read through their shortest decimal text, the total
rounded to 3 places, a check counted as tagged only when Open Food Facts tags the same
problem. tests/test_model.py holds the two implementations to the same answers.
"""

from __future__ import annotations

from pathlib import Path

import duckdb
import pandas as pd

from label_truth.nutrients import NUTRIENTS


def _per_100g(column: str, off_name: str) -> str:
    value = f"list_filter(nutriments, lambda x: x.name = '{off_name}')[1].\"100g\""
    return f"CAST(CAST({value} AS VARCHAR) AS DOUBLE) AS {column}"


def checked_frame(bronze: Path) -> pd.DataFrame:
    """One row per checked product: its values, the stage 1 rule results and its photo."""
    con = duckdb.connect()
    values = ", ".join(_per_100g(c, n) for c, n in NUTRIENTS.items())
    return con.sql(
        f"""
        WITH p AS (
          SELECT code, lang, product_name, brands, categories_tags, compared_to_category,
                 food_groups_tags, coalesce(data_quality_errors_tags, []) AS off_err,
                 list_filter(images, lambda i: i.key LIKE 'nutrition_%' AND i.rev IS NOT NULL)
                   AS nut,
                 {values}
          FROM read_parquet('{bronze.as_posix()}')
        ), f AS (
          SELECT *,
            coalesce(list_filter(nut, lambda i: i.key = 'nutrition_' || lang)[1], nut[1]) AS img,
            coalesce(list_filter(product_name, lambda n: n.lang = 'main')[1].text,
                     list_filter(product_name, lambda n: n.lang = lang)[1].text,
                     product_name[1].text) AS name,
            coalesce(energy_kcal, energy_kj / 4.184) AS kcal,
            4 * (carbohydrates - coalesce(polyols, 0)) + 2.4 * coalesce(polyols, 0)
              + 4 * proteins + 9 * fat + 2 * coalesce(fiber, 0) AS kcal_calc
          FROM p
          WHERE fat IS NOT NULL AND carbohydrates IS NOT NULL AND proteins IS NOT NULL
            AND coalesce(energy_kcal, energy_kj) IS NOT NULL AND coalesce(alcohol, 0) < 0.5
        ), c AS (
          SELECT code, name, brands, categories_tags, compared_to_category, food_groups_tags,
            img.key AS img_key, img.rev AS img_rev,
            energy_kcal, energy_kj, kcal, fat, saturated_fat, carbohydrates, sugars, fiber,
            proteins, salt,
            (kcal < (kcal_calc - 5) * 0.7 OR kcal > (kcal_calc + 5) * 1.3) AS c_energy,
            round(fat + carbohydrates + proteins + coalesce(salt, 0) + coalesce(fiber, 0), 3)
              > 105 AS c_total,
            coalesce(sugars > carbohydrates + 0.5, false) AS c_sugars,
            coalesce(saturated_fat > fat + 0.5, false) AS c_saturated,
            len(list_filter(off_err, lambda t: t LIKE
              '%energy-value-in-k%-does-not-match-value-computed-from-other-nutrients')) > 0
              AS o_energy,
            len(list_filter(off_err, lambda t: t LIKE '%value-total-over-%')) > 0 AS o_total,
            len(list_filter(off_err, lambda t: t LIKE '%sugars-greater-than-carbohydrates'
              OR t LIKE '%sugars-plus-starch-greater-than-carbohydrates')) > 0 AS o_sugars,
            len(list_filter(off_err, lambda t: t LIKE '%saturated-fat-greater-than-fat')) > 0
              AS o_saturated
          FROM f
        )
        SELECT *,
          c_energy OR c_total OR c_sugars OR c_saturated AS rule_flag,
          (c_energy AND o_energy) OR (c_total AND o_total) OR (c_sugars AND o_sugars)
            OR (c_saturated AND o_saturated) AS rule_tagged
        FROM c
        ORDER BY code
        """
    ).df()
