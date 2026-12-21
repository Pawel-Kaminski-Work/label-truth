import json

import pytest

from label_truth.site import build

STATIC = {"index.html": "<!DOCTYPE html>", "style.css": "", "app.js": "", "og.png": ""}
NOTE = {
    "code": "4027400148008",
    "photo": {"key": "nutrition_de", "rev": 10, "width": 400, "height": 381},
    "marks": [{"x": 63, "y": 56, "w": 36, "h": 7, "kind": "flag"}],
    "label_values": {},
    "label": "568 kJ / 134 kcal per 100 g.",
    "diagnosis": "The kilojoule figure went into the kilocalorie field.",
}


@pytest.mark.parametrize(
    ("code", "path"),
    [
        ("4027400148008", "402/740/014/8008"),
        ("123456789", "000/012/345/6789"),
        ("20316488", "20316488"),
    ],
)
def test_product_path_follows_the_open_food_facts_layout(code, path):
    assert build.product_path(code) == path


def _static(tmp_path, notes):
    static = tmp_path / "site"
    static.mkdir()
    for name, text in STATIC.items():
        (static / name).write_text(text, encoding="utf-8")
    (static / "examples.json").write_text(json.dumps(notes), encoding="utf-8")
    return static


def test_build_joins_notes_with_current_entries(tmp_path):
    static = _static(tmp_path, [NOTE, {**NOTE, "code": "gone"}])
    data = tmp_path / "gold"
    data.mkdir()
    (data / "metrics.json").write_text(json.dumps({"snapshot_date": "2026-12-19"}))
    (data / "history.json").write_text(json.dumps([{"snapshot_date": "2026-12-19"}]))
    entry = {"code": "4027400148008", "energy_kcal": 568.0, "findings": []}
    (data / "examples.json").write_text(json.dumps([entry]))

    latest = build.build(data, static, tmp_path / "out")

    assert latest["run"]["status"] == "succeeded"
    assert latest["metrics"] == {"snapshot_date": "2026-12-19"}
    out = tmp_path / "out"
    assert sorted(p.name for p in out.iterdir()) == [
        "app.js",
        "data",
        "index.html",
        "og.png",
        "style.css",
    ]
    examples = json.loads((out / "data" / "examples.json").read_text(encoding="utf-8"))
    assert [e["code"] for e in examples] == ["4027400148008"]
    assert examples[0]["energy_kcal"] == 568.0
    assert examples[0]["photo_url"] == (
        "https://images.openfoodfacts.org/images/products/402/740/014/8008/nutrition_de.10.400.jpg"
    )


def test_build_takes_the_scored_review_when_there_is_one(tmp_path):
    static = _static(tmp_path, [NOTE])
    state = tmp_path / "state"
    state.mkdir()
    review = tmp_path / "review"
    review.mkdir()

    build.build(state, static, tmp_path / "without", review=review)
    assert not (tmp_path / "without" / "data" / "stage2.json").exists()

    (review / "stage2-results.json").write_text(json.dumps({"review_id": "x"}))
    build.build(state, static, tmp_path / "with", review=review)
    copied = tmp_path / "with" / "data" / "stage2.json"
    assert json.loads(copied.read_text(encoding="utf-8")) == {"review_id": "x"}


def test_build_after_a_failed_first_run_has_no_numbers(tmp_path):
    static = _static(tmp_path, [NOTE])
    empty_state = tmp_path / "state"
    empty_state.mkdir()

    latest = build.build(empty_state, static, tmp_path / "out", failed=True)

    assert latest["run"]["status"] == "failed"
    assert latest["metrics"] is None
    data = tmp_path / "out" / "data"
    assert json.loads((data / "examples.json").read_text(encoding="utf-8")) == []
    assert json.loads((data / "history.json").read_text(encoding="utf-8")) == []
