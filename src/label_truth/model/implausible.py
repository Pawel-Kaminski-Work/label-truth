"""Two ways to rank products by how implausible their values look, for the same comparison.

Category-median rule: each value is compared with the median of the product's category,
in units of that category's spread (median absolute deviation).

Model: for each value, gradient boosting predicts it from the product's other values and
from the medians of its category and food group. Predictions are out of fold, so no
product is judged by a model that was trained on it. The size of the miss is the score.

Both work on a log scale and are put on one footing per value: a value's score is its
percentile among all products for that value, so the most extreme cases of each value rank
first. A product's score is that of its most extreme value.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.model_selection import KFold

# Value -> smallest step a label shows, so near-zero values do not dominate the log scale.
STEP = {
    "kcal": 1.0,
    "fat": 0.1,
    "saturated_fat": 0.1,
    "carbohydrates": 0.1,
    "sugars": 0.1,
    "proteins": 0.1,
    "salt": 0.01,
    "fiber": 0.1,
}
# The seven values every EU label must show. Fibre is optional on labels, so it only
# helps predict the others and is never scored itself.
SCORED = ("kcal", "fat", "saturated_fat", "carbohydrates", "sugars", "proteins", "salt")
MIN_PRODUCTS = 100
MIN_SPREAD = 0.15


def _tags(value) -> list[str]:
    return list(value) if isinstance(value, list | tuple | np.ndarray) else []


def categories(frame: pd.DataFrame, min_products: int = MIN_PRODUCTS) -> pd.Series:
    """A category with at least ``min_products`` products, for every product that has one.

    In order: the category Open Food Facts compares the product with; else the most
    specific of its own category tags (the one with the fewest products); else its most
    specific food group.
    """
    compared = frame["compared_to_category"].where(
        frame["compared_to_category"].map(lambda v: isinstance(v, str))
    )
    tags = frame["categories_tags"].map(_tags)
    groups = frame["food_groups_tags"].map(_tags)
    n_compared = compared.value_counts()
    n_tag = pd.Series([t for ts in tags for t in ts]).value_counts()
    n_group = pd.Series([g for gs in groups for g in gs]).value_counts()

    def pick(c, ts, gs):
        if isinstance(c, str) and n_compared.get(c, 0) >= min_products:
            return c
        usable = [t for t in ts if n_tag.get(t, 0) >= min_products]
        if usable:
            return min(usable, key=lambda t: n_tag[t])
        for g in reversed(gs):
            if n_group.get(g, 0) >= min_products:
                return f"group:{g}"
        return None

    return pd.Series(
        [pick(c, ts, gs) for c, ts, gs in zip(compared, tags, groups, strict=True)],
        index=frame.index,
        dtype=object,
    )


def log_values(frame: pd.DataFrame) -> pd.DataFrame:
    return pd.DataFrame({n: np.log(frame[n].clip(lower=0) + s) for n, s in STEP.items()})


def _group_stats(logs: pd.DataFrame, by: pd.Series) -> tuple[pd.DataFrame, pd.DataFrame]:
    grouped = logs.assign(_by=by.to_numpy()).groupby("_by")
    median = grouped.median()
    spread = grouped.agg(lambda s: (s - s.median()).abs().median() * 1.4826)
    return (
        median.reindex(by.to_numpy()).set_axis(logs.index),
        spread.reindex(by.to_numpy()).set_axis(logs.index),
    )


def _product_scores(per_value: pd.DataFrame) -> tuple[pd.Series, pd.Series]:
    pct = per_value.rank(pct=True)
    score = pct.max(axis=1, skipna=True)
    value = pct.fillna(-1).idxmax(axis=1).where(score.notna())
    return score, value


def median_scores(frame: pd.DataFrame, category: pd.Series) -> pd.DataFrame:
    """The category-median rule: score, the value behind it, and the category medians."""
    logs = log_values(frame)
    median, spread = _group_stats(logs, category)
    z = (logs[list(SCORED)] - median[list(SCORED)]).abs() / spread[list(SCORED)].clip(
        lower=MIN_SPREAD
    )
    score, value = _product_scores(z)
    out = pd.DataFrame({"median_score": score, "median_value": value})
    for n in SCORED:
        out[f"median_{n}"] = np.exp(median[n]) - STEP[n]
    return out


def model_scores(
    frame: pd.DataFrame, category: pd.Series, folds: int = 5, seed: int = 0
) -> pd.DataFrame:
    """The model: score, the value behind it, and the out-of-fold prediction of each value."""
    logs = log_values(frame)
    group = frame["food_groups_tags"].map(lambda g: _tags(g)[-1] if len(_tags(g)) else None)
    cat_median, _ = _group_stats(logs, category)
    group_median, _ = _group_stats(logs, group)
    features = pd.concat(
        [logs, cat_median.add_prefix("category_"), group_median.add_prefix("group_")], axis=1
    )
    misses = pd.DataFrame(index=frame.index, columns=list(SCORED), dtype=float)
    out = pd.DataFrame(index=frame.index)
    split = KFold(n_splits=folds, shuffle=True, random_state=seed)
    for n in SCORED:
        y = logs[n].to_numpy()
        known = ~np.isnan(y)
        x = features.drop(columns=[n]).to_numpy()
        predicted = np.full(len(frame), np.nan)
        for train, test in split.split(x):
            train = train[known[train]]
            model = HistGradientBoostingRegressor(
                loss="absolute_error", max_iter=300, learning_rate=0.1, random_state=seed
            )
            model.fit(x[train], y[train])
            predicted[test] = model.predict(x[test])
        misses[n] = np.abs(y - predicted)
        out[f"model_{n}"] = np.exp(predicted) - STEP[n]
    out["model_score"], out["model_value"] = _product_scores(misses)
    return out


def top(score: pd.Series, k: int) -> pd.Series:
    """The ``k`` highest scores, ties broken by position (the frame is sorted by code)."""
    return score.rank(ascending=False, method="first") <= k
