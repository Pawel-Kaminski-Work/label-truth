"""Run reports shared by the ingest and the pipeline."""

import os


def write_step_summary(lines: list[str]) -> None:
    """Append a Markdown summary when running inside GitHub Actions."""
    path = os.environ.get("GITHUB_STEP_SUMMARY")
    if path:
        with open(path, "a", encoding="utf-8") as summary:
            summary.write("\n".join(lines) + "\n")
