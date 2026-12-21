"""Build the static page: the files in site/ plus the data of the latest run.

    python -m label_truth.site.build --data data/gold --out _site
    python -m label_truth.site.build --data state --out _site --failed

With --failed, the run that builds the page did not finish. The data folder then holds
the state saved by the last good run, and the page says that the latest run failed.

The scored stage 2 review (review/stage2-results.json) goes along when it exists; it is a
fixed sample, not a daily number, so it does not depend on the run.
"""

from __future__ import annotations

import argparse
import json
import shutil
from datetime import UTC, datetime
from pathlib import Path

STATIC_FILES = ("index.html", "style.css", "app.js", "og.png")
PHOTO_HOST = "https://images.openfoodfacts.org/images/products"
PRODUCT_PAGE = "https://world.openfoodfacts.org/product"


def product_path(code: str) -> str:
    """The image folder of a product: long codes padded to 13 digits and split 3/3/3/rest."""
    if len(code) <= 8:
        return code
    code = code.zfill(13)
    return f"{code[:3]}/{code[3:6]}/{code[6:9]}/{code[9:]}"


def photo_url(code: str, key: str, rev: int, size: int | str = 400) -> str:
    return f"{PHOTO_HOST}/{product_path(code)}/{key}.{rev}.{size}.jpg"


def merge_examples(curated: list[dict], entries: list[dict]) -> list[dict]:
    """Hand-made notes on each example, joined with its current entry from the run.

    An example whose product is no longer in the export is left out.
    """
    current = {e["code"]: e for e in entries}
    merged = []
    for note in curated:
        entry = current.get(note["code"])
        if entry is None:
            continue
        photo = note["photo"]
        merged.append(
            {
                **entry,
                "product_url": f"{PRODUCT_PAGE}/{note['code']}",
                "photo_url": photo_url(note["code"], photo["key"], photo["rev"]),
                "photo_width": photo["width"],
                "photo_height": photo["height"],
                "marks": note["marks"],
                "label_values": note["label_values"],
                "label": note["label"],
                "diagnosis": note["diagnosis"],
            }
        )
    return merged


def _read(path: Path, default):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else default


def build(
    data: Path, static: Path, out: Path, failed: bool = False, review: Path | None = None
) -> dict:
    """Write the page to ``out`` and return what went into data/latest.json."""
    latest = {
        "run": {
            "status": "failed" if failed else "succeeded",
            "finished_at": datetime.now(UTC).isoformat(timespec="seconds"),
        },
        "metrics": _read(data / "metrics.json", None),
    }
    curated = _read(static / "examples.json", [])
    examples = merge_examples(curated, _read(data / "examples.json", []))

    out.mkdir(parents=True, exist_ok=True)
    for name in STATIC_FILES:
        shutil.copyfile(static / name, out / name)
    (out / "data").mkdir(exist_ok=True)
    for name, content in (
        ("latest", latest),
        ("history", _read(data / "history.json", [])),
        ("examples", examples),
    ):
        (out / "data" / f"{name}.json").write_text(json.dumps(content), encoding="utf-8")
    stage2 = review / "stage2-results.json" if review else None
    if stage2 and stage2.exists():
        shutil.copyfile(stage2, out / "data" / "stage2.json")
    return latest


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--data", type=Path, required=True, help="Gold folder or saved state")
    parser.add_argument("--static", type=Path, default=Path("site"))
    parser.add_argument("--out", type=Path, default=Path("_site"))
    parser.add_argument("--failed", action="store_true", help="The latest run did not finish")
    parser.add_argument("--review", type=Path, default=Path("review"), help="Scored review")
    args = parser.parse_args(argv)
    latest = build(args.data, args.static, args.out, args.failed, args.review)
    print(f"Page built in {args.out}: run {latest['run']['status']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
