import json
from pathlib import Path

import pytest

from label_truth.model import score

REVIEW = Path(__file__).resolve().parents[1] / "review"


@pytest.mark.parametrize(
    ("errors", "n", "interval"),
    [(5, 10, (0.2366, 0.7634)), (0, 10, (0.0, 0.2775)), (10, 10, (0.7225, 1.0))],
)
def test_wilson_matches_published_values(errors, n, interval):
    lo, hi = score.wilson(errors, n)
    assert lo == pytest.approx(interval[0], abs=1e-4)
    assert hi == pytest.approx(interval[1], abs=1e-4)


def test_difference_interval_adds_one_error_and_one_non_error_to_each_list():
    # 9 of 10 against 3 of 10: shares 10/12 and 4/12, variance (10*2 + 4*8) / 12**3.
    lo, hi = score.difference_interval([(1.0, 9, 10)], [(1.0, 3, 10)])
    half = 1.959964 * (52 / 12**3) ** 0.5
    assert lo == pytest.approx(0.5 - half)
    assert hi == pytest.approx(0.5 + half)


def test_a_correction_must_match_the_verdict_it_replaces():
    verdicts = {"1": {"code": "1", "verdict": "match", "differs": []}}
    good = {
        "code": "1",
        "was": {"verdict": "match", "differs": []},
        "now": {"verdict": "error", "differs": ["energy"]},
        "decided": "2026-12-21",
    }
    fixed = score.apply_corrections(verdicts, [good])
    assert fixed["1"]["verdict"] == "error" and fixed["1"]["differs"] == ["energy"]
    assert verdicts["1"]["verdict"] == "match"
    stale = {**good, "was": {"verdict": "unsure", "differs": []}}
    with pytest.raises(ValueError):
        score.apply_corrections(verdicts, [stale])


def test_a_method_scores_only_for_the_value_it_points_at():
    product = {
        "rules": {"energy": False, "total": False, "sugars": True, "saturated": False},
        "model": {"value": "kcal"},
        "median": None,
    }
    error = lambda *marked: {"verdict": "error", "differs": list(marked)}  # noqa: E731
    assert score.value_hit("model", product, error("energy"))
    assert not score.value_hit("model", product, error("salt"))
    assert not score.value_hit("median", product, error("energy"))
    assert score.value_hit("rules_tagged", product, error("carbohydrates"))
    assert not score.value_hit("rules_tagged", product, error("salt"))
    assert not score.value_hit("model", product, {"verdict": "match", "differs": []})


def test_cannot_tell_is_left_out_and_the_rules_are_weighted_by_size():
    lists_record = {
        "review_id": "t",
        "snapshot_date": "2026-12-20",
        "with_photo": {"rules_untagged": 100, "rules_tagged": 300},
        "drawn": {
            "rules_untagged": ["u1", "u2"],
            "rules_tagged": ["t1", "t2"],
            "model": ["m1", "m2", "m3"],
            "median": ["d1", "d2"],
        },
        "products": {
            code: {
                "rules": {"energy": True, "total": False, "sugars": False, "saturated": False},
                "model": {"value": "kcal"},
                "median": {"value": "salt"},
            }
            for code in ("u1", "u2", "t1", "t2", "m1", "m2", "m3", "d1", "d2")
        },
    }
    v = lambda verdict, *marked: {"verdict": verdict, "differs": list(marked)}  # noqa: E731
    verdicts = {
        "u1": v("error", "fat"),
        "u2": v("match"),
        "t1": v("error", "salt"),
        "t2": v("error", "energy"),
        "m1": v("error", "energy"),
        "m2": v("unsure"),
        "m3": v("match"),
        "d1": v("match"),
        "d2": v("error", "salt"),
    }
    result = score.score(lists_record, verdicts, [])
    model = result["lists"]["model"]
    assert (model["judged"], model["unsure"], model["product"]["errors"]) == (2, 1, 1)
    # Untagged: 1 of 2 named; tagged: 1 of 2 named (salt is not an energy value).
    assert result["lists"]["rules_tagged"]["value"]["errors"] == 1
    assert result["rules"]["value"]["share"] == pytest.approx(0.25 * 0.5 + 0.75 * 0.5)
    assert result["rules"]["product"]["share"] == pytest.approx(0.25 * 0.5 + 0.75 * 1.0)
    assert result["verdicts"] == {"error": 5, "match": 3, "unsure": 1}


def test_the_published_results_are_what_the_committed_verdicts_score():
    published = json.loads((REVIEW / "stage2-results.json").read_text(encoding="utf-8"))
    assert score.score(*score.load(REVIEW, "stage2-2026-12-20")) == published
