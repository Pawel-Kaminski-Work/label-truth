"""Draw the blind review sample of stage 2 from one bronze snapshot.

    python -m label_truth.model.sample --bronze data/bronze/products.parquet --out review

Three methods each flag the same number of products, K, the number the stage 1 rules
flag in this snapshot: the stage 1 rules themselves, the category-median rule and the
model. From each list a fixed number of products with a nutrition photo is drawn at
random, independently. The reviewer sees the union in shuffled order and never sees
which list a product came from.

Writes two files:
- ``stage2-sample.js``: what the review page shows, and nothing about the lists;
- ``stage2-lists.json``: the seed, the sizes, which lists each product was drawn for and
  what each method saw in it, for scoring the verdicts afterwards.
"""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

import numpy as np
import pandas as pd

from label_truth.model import implausible
from label_truth.model.frame import checked_frame
from label_truth.site.build import PRODUCT_PAGE, photo_url

SIZES = {"rules_untagged": 30, "rules_tagged": 30, "model": 30, "median": 30}
SEED = 20261220
SHOWN = (
    "energy_kcal",
    "energy_kj",
    "fat",
    "saturated_fat",
    "carbohydrates",
    "sugars",
    "fiber",
    "proteins",
    "salt",
)


def scored(frame: pd.DataFrame) -> pd.DataFrame:
    category = implausible.categories(frame)
    return pd.concat(
        [
            frame.assign(category=category),
            implausible.median_scores(frame, category),
            implausible.model_scores(frame, category),
        ],
        axis=1,
    )


def lists(frame: pd.DataFrame) -> dict[str, pd.Series]:
    """Membership of each list; the model and the median rule flag as many as the rules."""
    k = int(frame["rule_flag"].sum())
    return {
        "rules_untagged": frame["rule_flag"] & ~frame["rule_tagged"],
        "rules_tagged": frame["rule_flag"] & frame["rule_tagged"],
        "model": implausible.top(frame["model_score"], k),
        "median": implausible.top(frame["median_score"], k),
    }


def draw(
    frame: pd.DataFrame, members: dict[str, pd.Series], sizes: dict[str, int], seed: int
) -> dict[str, list[str]]:
    """A random draw from each list, among products with a nutrition photo.

    Each list draws from its own random stream, so changing one list's size leaves the
    others' draws as they were.
    """
    with_photo = frame["img_key"].notna()
    drawn = {}
    for name, size in sizes.items():
        rng = np.random.default_rng([seed, *name.encode()])
        pool = frame.loc[members[name] & with_photo, "code"].to_numpy()
        drawn[name] = sorted(rng.choice(pool, size=min(size, len(pool)), replace=False))
    return drawn


def _number(value) -> float | None:
    return None if value is None or (isinstance(value, float) and math.isnan(value)) else value


def review_items(frame: pd.DataFrame, codes: list[str], seed: int) -> list[dict]:
    """What the reviewer sees, in shuffled order: the entry and its label photo."""
    rows = frame.set_index("code").loc[codes]
    order = np.random.default_rng(seed + 1).permutation(len(codes))
    items = []
    for i in order:
        code = codes[i]
        r = rows.loc[code]
        items.append(
            {
                "code": code,
                "name": r["name"] if isinstance(r["name"], str) else None,
                "brands": r["brands"] if isinstance(r["brands"], str) else None,
                "photo_url": photo_url(code, r["img_key"], int(r["img_rev"]), "full"),
                "product_url": f"{PRODUCT_PAGE}/{code}",
                "values": {n: _number(float(r[n])) for n in SHOWN},
            }
        )
    return items


def method_view(row: pd.Series, members: dict[str, bool]) -> dict:
    """What each method saw in one product, kept away from the reviewer."""
    return {
        "in_lists": sorted(name for name, inside in members.items() if inside),
        "rules": {c: bool(row[f"c_{c}"]) for c in ("energy", "total", "sugars", "saturated")},
        "rules_tagged": bool(row["rule_tagged"]),
        "category": row["category"],
        "model": {
            "value": row["model_value"],
            "score": round(float(row["model_score"]), 6),
            "expected": round(float(row[f"model_{row['model_value']}"]), 3),
        },
        "median": None
        if not isinstance(row["median_value"], str)
        else {
            "value": row["median_value"],
            "score": round(float(row["median_score"]), 6),
            "category_median": round(float(row[f"median_{row['median_value']}"]), 3),
        },
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--bronze", type=Path, required=True)
    parser.add_argument("--out", type=Path, default=Path("review"))
    parser.add_argument("--seed", type=int, default=SEED)
    args = parser.parse_args(argv)

    record = json.loads(args.bronze.with_suffix(".json").read_text(encoding="utf-8"))
    snapshot_date = record["exported_at"][:10]
    frame = scored(checked_frame(args.bronze))
    members = lists(frame)
    drawn = draw(frame, members, SIZES, args.seed)
    codes = sorted({c for cs in drawn.values() for c in cs})
    review_id = f"stage2-{snapshot_date}"

    args.out.mkdir(parents=True, exist_ok=True)
    sample = {
        "id": review_id,
        "snapshot_date": snapshot_date,
        "items": review_items(frame, codes, args.seed),
    }
    (args.out / "stage2-sample.js").write_text(
        "// The products to review, shuffled. Written by label_truth.model.sample.\n"
        f"window.REVIEW = {json.dumps(sample, ensure_ascii=False, indent=1)};\n",
        encoding="utf-8",
    )
    by_code = frame.set_index("code")
    with_photo = frame["img_key"].notna()
    lists_record = {
        "review_id": review_id,
        "snapshot_date": snapshot_date,
        "source_revision": record["revision"],
        "seed": args.seed,
        "checked": len(frame),
        "k": int(frame["rule_flag"].sum()),
        "list_sizes": {n: int(m.sum()) for n, m in members.items()},
        "with_photo": {n: int((m & with_photo).sum()) for n, m in members.items()},
        "overlaps": {
            f"{a}&{b}": int((members[a] & members[b]).sum())
            for a, b in [
                ("model", "median"),
                ("model", "rules_untagged"),
                ("model", "rules_tagged"),
                ("median", "rules_untagged"),
                ("median", "rules_tagged"),
            ]
        },
        "sample_sizes": SIZES,
        "drawn": drawn,
        "products": {
            code: method_view(
                by_code.loc[code],
                {n: bool(m[frame["code"] == code].iloc[0]) for n, m in members.items()},
            )
            for code in codes
        },
    }
    (args.out / "stage2-lists.json").write_text(
        json.dumps(lists_record, ensure_ascii=False, indent=1), encoding="utf-8"
    )
    print(
        f"{review_id}: {len(codes)} products to review from {lists_record['checked']} checked, "
        f"K = {lists_record['k']}"
    )
    print(json.dumps({k: lists_record[k] for k in ("list_sizes", "with_photo", "overlaps")}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
