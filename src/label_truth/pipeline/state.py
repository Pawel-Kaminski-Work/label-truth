"""State kept between daily runs: earlier findings and the history of daily numbers.

The scheduled workflow keeps these files as assets of a GitHub release and puts them in
a local directory before a run:

    findings-YYYY-MM-DD.tar.gz   gold findings of one run (the last seven are kept)
    history.json                 one entry of daily numbers per snapshot date
"""

from __future__ import annotations

import json
import re
import tarfile
import tempfile
from datetime import date
from pathlib import Path

from pyspark.sql import DataFrame
from pyspark.sql import functions as F

_FINDINGS = re.compile(r"^findings-(\d{4}-\d{2}-\d{2})\.tar\.gz$")


def previous_findings_archive(state_dir: Path, today: date) -> tuple[date, Path] | None:
    """The newest findings archive from before today; a rerun never compares with itself."""
    found = []
    for path in state_dir.glob("findings-*.tar.gz"):
        match = _FINDINGS.match(path.name)
        if match and date.fromisoformat(match[1]) < today:
            found.append((date.fromisoformat(match[1]), path))
    return max(found) if found else None


def unpack_findings(archive: Path) -> str:
    """Extract an archive made with `tar -czf ... -C data/gold findings`; return the folder."""
    target = Path(tempfile.mkdtemp())
    with tarfile.open(archive) as tar:
        tar.extractall(target, filter="data")
    return str(target / "findings")


def changes(checked: DataFrame, previous: DataFrame, previous_date: date) -> dict:
    """What changed since the previous run, counted in products."""
    before = previous.select("code").distinct()
    flagged_now = checked.where("flagged").select("code")
    clean_now = checked.where(~F.col("flagged")).select("code")
    return {
        "previous_snapshot_date": previous_date.isoformat(),
        "new": flagged_now.join(before, "code", "left_anti").count(),
        "still_flagged": flagged_now.join(before, "code", "left_semi").count(),
        "fixed": before.join(clean_now, "code", "left_semi").count(),
        "no_longer_checked": before.join(checked.select("code"), "code", "left_anti").count(),
    }


def updated_history(state_dir: Path | None, entry: dict) -> list[dict]:
    """The history with today's entry added, replacing an earlier run of the same date."""
    path = state_dir / "history.json" if state_dir else None
    history = json.loads(path.read_text(encoding="utf-8")) if path and path.exists() else []
    history = [h for h in history if h["snapshot_date"] != entry["snapshot_date"]] + [entry]
    return sorted(history, key=lambda h: h["snapshot_date"])
