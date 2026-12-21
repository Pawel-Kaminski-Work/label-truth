"""Score the stage 2 review: how many of each method's flags are real errors.

    python -m label_truth.model.score --review review

Reads the frozen lists (``stage2-lists.json``), the verdicts as exported from the review
page and the reviewer's corrections, and writes ``stage2-results.json``. The rules of
scoring were fixed before the first verdict (``review/README.md``):

- per product: the share of a list's judged products with an error. "Can't tell" is
  reported apart and counted neither way;
- per named value: the model and the category-median rule score only when the value they
  named is marked as differing; a stage 1 rule scores when a value it uses is marked;
- the stage 1 rules as a whole weigh their two lists by how many products with a photo
  each holds, not by how many were drawn.

Intervals are 95%. A list's share has a Wilson interval. The weighted rules and every
difference have a normal interval on shares with one error and one non-error added to each
list (Agresti and Caffo), which keeps its coverage at samples of this size. A method is
called better than another only when the interval of the difference excludes zero.

Uses the standard library only.
"""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

Z = 1.959964
VERDICTS = ("error", "match", "unsure")
RULES = ("rules_untagged", "rules_tagged")
METHODS = ("model", "median")
# The values each stage 1 rule computes with, as the review page names them.
RULE_VALUES = {
    "energy": {"energy", "fat", "carbohydrates", "proteins", "fiber"},
    "total": {"fat", "carbohydrates", "proteins", "salt", "fiber"},
    "sugars": {"sugars", "carbohydrates"},
    "saturated": {"saturated_fat", "fat"},
}
# The model and the median rule call energy "kcal"; the review page calls it "energy".
REVIEW_NAME = {"kcal": "energy"}
COMPARISONS = {
    "model_vs_rules": ("model", "rules"),
    "model_vs_median": ("model", "median"),
    "median_vs_rules": ("median", "rules"),
}


def wilson(errors: int, n: int) -> tuple[float, float]:
    """The Wilson score interval of a share."""
    if n == 0:
        raise ValueError("no judged products")
    p = errors / n
    d = 1 + Z * Z / n
    centre = (p + Z * Z / (2 * n)) / d
    half = Z * math.sqrt(p * (1 - p) / n + Z * Z / (4 * n * n)) / d
    return max(0.0, centre - half), min(1.0, centre + half)


def _adjusted(errors: int, n: int) -> tuple[float, float]:
    """The share and its variance with one error and one non-error added."""
    p = (errors + 1) / (n + 2)
    return p, p * (1 - p) / (n + 2)


def weighted_interval(parts: list[tuple[float, int, int]]) -> tuple[float, float]:
    """Interval of a weighted share; parts are (weight, errors, judged), weights sum to 1."""
    centre = sum(w * _adjusted(x, n)[0] for w, x, n in parts)
    half = Z * math.sqrt(sum(w * w * _adjusted(x, n)[1] for w, x, n in parts))
    return max(0.0, centre - half), min(1.0, centre + half)


def difference_interval(
    a: list[tuple[float, int, int]], b: list[tuple[float, int, int]]
) -> tuple[float, float]:
    """Interval of share(a) - share(b), each given as weighted parts."""
    centre = sum(w * _adjusted(x, n)[0] for w, x, n in a) - sum(
        w * _adjusted(x, n)[0] for w, x, n in b
    )
    var = sum(w * w * _adjusted(x, n)[1] for w, x, n in a + b)
    half = Z * math.sqrt(var)
    return max(-1.0, centre - half), min(1.0, centre + half)


def apply_corrections(verdicts: dict[str, dict], corrections: list[dict]) -> dict[str, dict]:
    """The verdicts with the reviewer's corrections; a correction must match what it replaces."""
    out = dict(verdicts)
    for c in corrections:
        current = out[c["code"]]
        was = {"verdict": current["verdict"], "differs": sorted(current["differs"])}
        if was != {"verdict": c["was"]["verdict"], "differs": sorted(c["was"]["differs"])}:
            raise ValueError(f"correction of {c['code']} expects {c['was']}, the verdict is {was}")
        out[c["code"]] = {**current, **c["now"], "corrected": c["decided"]}
    return out


def value_hit(list_name: str, product: dict, verdict: dict) -> bool:
    """Did the method that drew this product point at a value the reviewer marked?"""
    if verdict["verdict"] != "error":
        return False
    marked = set(verdict["differs"])
    if list_name in RULES:
        return any(on and RULE_VALUES[rule] & marked for rule, on in product["rules"].items())
    named = product[list_name]
    return bool(named) and REVIEW_NAME.get(named["value"], named["value"]) in marked


def _share(errors: int, n: int) -> dict:
    lo, hi = wilson(errors, n)
    return {
        "errors": errors,
        "share": round(errors / n, 4),
        "interval": [round(lo, 4), round(hi, 4)],
    }


def score(lists_record: dict, verdicts: dict[str, dict], corrections: list[dict]) -> dict:
    verdicts = apply_corrections(verdicts, corrections)
    products = lists_record["products"]
    lists = {}
    for name, codes in lists_record["drawn"].items():
        judged = [c for c in codes if verdicts[c]["verdict"] != "unsure"]
        n = len(judged)
        lists[name] = {
            "drawn": len(codes),
            "unsure": len(codes) - n,
            "judged": n,
            "product": _share(sum(verdicts[c]["verdict"] == "error" for c in judged), n),
            "value": _share(sum(value_hit(name, products[c], verdicts[c]) for c in judged), n),
        }

    weights = {name: lists_record["with_photo"][name] for name in RULES}
    total = sum(weights.values())

    def parts(method: str, measure: str) -> list[tuple[float, int, int]]:
        names = RULES if method == "rules" else (method,)
        w = {name: (weights[name] / total if method == "rules" else 1.0) for name in names}
        return [(w[name], lists[name][measure]["errors"], lists[name]["judged"]) for name in names]

    def point(method: str, measure: str) -> float:
        return sum(w * x / n for w, x, n in parts(method, measure))

    rules = {"weights": weights}
    for measure in ("product", "value"):
        lo, hi = weighted_interval(parts("rules", measure))
        rules[measure] = {
            "share": round(point("rules", measure), 4),
            "interval": [round(lo, 4), round(hi, 4)],
        }

    comparisons = {}
    for key, (a, b) in COMPARISONS.items():
        comparisons[key] = {}
        for measure in ("product", "value"):
            lo, hi = difference_interval(parts(a, measure), parts(b, measure))
            comparisons[key][measure] = {
                "difference": round(point(a, measure) - point(b, measure), 4),
                "interval": [round(lo, 4), round(hi, 4)],
                "settled": lo > 0 or hi < 0,
            }

    counts = {v: sum(x["verdict"] == v for x in verdicts.values()) for v in VERDICTS}
    return {
        "review_id": lists_record["review_id"],
        "snapshot_date": lists_record["snapshot_date"],
        "verdicts": counts,
        "corrections": len(corrections),
        "lists": lists,
        "rules": rules,
        "comparisons": comparisons,
    }


def load(review: Path, review_id: str) -> tuple[dict, dict[str, dict], list[dict]]:
    read = lambda name: json.loads((review / name).read_text(encoding="utf-8"))  # noqa: E731
    lists_record = read("stage2-lists.json")
    exported = read(f"{review_id}-verdicts.json")
    corrections_file = review / f"{review_id}-corrections.json"
    corrections = read(corrections_file.name)["corrections"] if corrections_file.exists() else []
    return lists_record, {v["code"]: v for v in exported["verdicts"]}, corrections


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--review", type=Path, default=Path("review"))
    parser.add_argument("--id", default="stage2-2026-12-20")
    args = parser.parse_args(argv)
    result = score(*load(args.review, args.id))
    out = args.review / "stage2-results.json"
    out.write_text(json.dumps(result, indent=1) + "\n", encoding="utf-8", newline="\n")
    for name, r in result["lists"].items():
        print(
            f"{name:<15} judged {r['judged']:>2} (can't tell {r['unsure']}): "
            f"product {r['product']['share']:.0%}, named value {r['value']['share']:.0%}"
        )
    for key, c in result["comparisons"].items():
        v = c["value"]
        print(
            f"{key:<16} named value {v['difference']:+.0%} {v['interval']} settled={v['settled']}"
        )
    print(f"Written {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
