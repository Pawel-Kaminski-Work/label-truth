# Label Truth

**Does the product data match the label?**

![A nutrition table entered as 568 kcal, marked in yellow; the label says 568 kJ, which is 134 kcal.](site/og.png)

Label Truth checks product data from [Open Food Facts](https://world.openfoodfacts.org). Every day a pipeline takes the products sold in Poland, Germany and the Netherlands, finds entries whose nutrition values contradict each other, and publishes the numbers on a static page. Later stages add a model that flags implausible values and an open-weight vision model that reads the nutrition table from the label photo. When that model is confident, the fix goes through on its own. When it is not, a person decides.

**Live page: [pawel-kaminski-work.github.io/label-truth](https://pawel-kaminski-work.github.io/label-truth/)**, rebuilt after every daily run.

> **Status: stage 1 of 4 runs; stage 2 is in progress.** The daily pipeline and the page run. Stage 2 has drawn a blind sample of 120 products, which is being checked by hand against the label photos.

## Why

Every company that keeps product master data has the same problem: values typed in from a supplier's email do not match the product. Good automation knows its limits. When it is confident it should handle the case end to end, and when it is not it should say so and hand the case to a person. Success is measured by how much work actually disappears, not by how good the demo looks.

## First numbers

From the Open Food Facts export of 19 December 2026. The page shows the numbers of the latest daily run.

| | |
|---|---:|
| Products sold in Poland, Germany or the Netherlands | 584,324 |
| Checked: the entry has energy, fat, carbohydrate and protein | 318,317 |
| Entries whose values contradict each other | 7,250 (2.3%) |
| Of those, already tagged by Open Food Facts' own quality checks | 4,727 |

| Check | Entries | Tagged by Open Food Facts |
|---|---:|---:|
| Energy does not match fat, carbohydrate and protein | 5,885 | 4,408 |
| Nutrients add up to more than 105 g per 100 g | 1,244 | 312 |
| Sugars exceed carbohydrate | 236 | 87 |
| Saturated fat exceeds fat | 133 | 55 |

The entered value is not the truth: it is the thing under suspicion. Some flags are false alarms (lemon juice gets part of its energy from citric acid, which the energy rule leaves out), so stage 2 measures how many flags are real on a sample checked by hand against the label photo.

## How it works

```
Open Food Facts daily export (Parquet, 7.9 GB on Hugging Face)
   │  ingest: download that day's revision, keep the products sold in PL, DE and NL  (DuckDB)
   ▼
bronze   the selected columns as published, plus a record of the export revision
   │                                                                                (PySpark)
   ▼
silver   one row per product, nutrients per 100 g as plain columns
   ▼
gold     one row per contradiction, and the day's numbers per check and country
   │     data-quality expectations: a run that breaks one publishes nothing
   ▼
page     static HTML, CSS and JavaScript plus three JSON files, rebuilt after every run
```

- A scheduled GitHub Actions workflow runs every day at 12:30 UTC, an hour after Open Food Facts refreshes the export. Results are dated by the export, not by the run, so a missed refresh never looks like a new day.
- Each run compares its findings with the previous run's: new contradictions, entries fixed in Open Food Facts, and entries no longer checked. The findings of the last seven runs and the history of daily numbers are kept as assets of the `pipeline-state` pre-release.
- Every check is compared only with the Open Food Facts quality tag for the same problem, so the page can say which contradictions Open Food Facts already knows about.
- Kilojoules are not compared with kilocalories: some kJ values in the export are calculated by Open Food Facts rather than entered.

## Run it yourself

Python 3.12 or later. The pipeline needs Java 17 for Spark; on Databricks, install the package without the `spark` extra and it uses the cluster's session.

```sh
pip install -e ".[dev,spark]"

# Bronze: downloads about 8 GB, keeps about 80 MB
python -m label_truth.ingest.snapshot --out data/bronze/products.parquet

# Silver, gold, metrics.json, history.json and the current entries of the example products
python -m label_truth.pipeline.run --bronze data/bronze/products.parquet --out data \
    --examples site/examples.json

# The page
python -m label_truth.site.build --data data/gold --out _site
python -m http.server 8080 --directory _site
```

Tests: `pytest`. The Spark tests are skipped when PySpark is not installed; CI sets `REQUIRE_SPARK=1` so that they can never be skipped there.

## Repository layout

```
src/label_truth/ingest/     snapshot of the Open Food Facts export (bronze)
src/label_truth/pipeline/   silver, gold, data-quality expectations, state between runs
src/label_truth/site/       builds the page from the data of a run
src/label_truth/model/      stage 2: two rankings of implausible values and the blind review sample
site/                       the page, the hand-picked example products and the preview image
review/                     the stage 2 sample, its scoring rules and the page used to judge it
tests/
.github/workflows/          CI (tests, lint, secret scan) and the daily pipeline, which also publishes the page
```

## Stages

| Stage | What you will see |
|---|---|
| 1. Ingest and data layers | A page refreshed every day, showing how many products have internally inconsistent values. **Running.** |
| 2. Machine learning on numbers | A model that flags implausible values, compared honestly with a simple rule. **In progress:** [the blind review](review/README.md) |
| 3. Vision model with a confidence gate | The label photo, the model's reading, its confidence and the decision. The error rate is measured on a hand-checked sample and shown with its sample size |
| 4. Power BI | A semantic model on the gold layer, with row-level security by country |

## Data and licences

Contains data from [Open Food Facts](https://world.openfoodfacts.org), available under the [Open Database License (ODbL)](https://opendatacommons.org/licenses/odbl/1-0/). Product images are by Open Food Facts contributors and are available under [CC BY-SA](https://creativecommons.org/licenses/by-sa/3.0/); the page loads them from Open Food Facts and credits them.

This repository holds code, a few hand-written notes on the example labels and, in `review/`, the 120 products of the stage 2 sample. Everything else is downloaded at run time. The stage 2 sample and the tables the pipeline publishes as release assets are derived from Open Food Facts and are released under the ODbL.

The code is released under the [MIT licence](LICENSE).

## Author

Paweł Kamiński · [LinkedIn](https://www.linkedin.com/in/pawe%C5%82-kami%C5%84ski-80b163166/)
