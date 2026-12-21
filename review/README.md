# Review

Hand-checked verdicts are the only ground truth in this project: the label photo decides,
never the entered value and never an Open Food Facts tag.

## Stage 2 sample

`stage2-sample.js` holds 120 products from the export of 20 Dec 2026, drawn at random by
`python -m label_truth.model.sample` (seed 20261220) from four lists of the same snapshot:

| List | Drawn | What it answers |
|---|---|---|
| Stage 1 rules, entries Open Food Facts does not tag | 30 | how many of the untagged flags are real errors |
| Stage 1 rules, entries Open Food Facts tags | 30 | the same for the tagged ones |
| Model, top K | 30 | how many of the model's flags are real errors |
| Category-median rule, top K | 30 | the same for the simple rival |

K is the number of products the stage 1 rules flag in the snapshot (7,252), so all three
methods flag the same number. Only products with a nutrition photo are drawn.
`stage2-lists.json` records the lists, their sizes and what each method saw in every
drawn product. The review page does not load it, so the reviewer never sees which list a
product came from.

Each list draws from its own random stream, so no list's draw depends on another's size.

## How the verdicts are scored

Fixed before the first verdict:

- **Per product.** The share of a list's drawn products judged Error, among those that
  could be judged. "Can't tell" is reported separately, never counted either way.
- **Per named value.** The model and the category-median rule each name the value they
  find implausible; they score only when that value is among the ones marked as differing.
  A stage 1 rule scores when a value it uses is marked: energy (kcal, fat, carbohydrate,
  protein, fibre), the 105 g total (fat, carbohydrate, protein, salt, fibre), sugars
  (sugars, carbohydrate), saturated fat (saturated fat, fat). Without this, a method that picked
  products at random would still score at the general error rate of the database.
- **The stage 1 rules as a whole** weigh their two parts by size with a photo (1,449
  untagged, 2,914 tagged), not by the number drawn.
- With 30 verdicts per list, a share is known to about ±15–18 percentage points (95%). One
  method is called better than another only when the interval of the difference excludes
  zero; otherwise the page says this sample does not settle it.

## Verdicts and result

- `stage2-2026-12-20-verdicts.json`: the verdicts as exported from the review page, unchanged.
- `stage2-2026-12-20-corrections.json`: corrections the reviewer decided after the review, each
  with what it replaces and why. There is one: the first verdict of the review was given before
  the page said how to mark a value that differs.
- `stage2-results.json`: the result, written by `python -m label_truth.model.score --review review`.
  A test checks that it is what the committed verdicts and corrections score.

63 products had a wrong value, 43 matched the label and 14 could not be judged. When a stage 1
rule flags an entry, a value it computes with is wrong in 68% of cases (95% interval 55–78%); for
the model's flags, the value it points at is wrong in 38% (21–57%). The rules are ahead by 30
points (interval 6 to 50). The other comparisons are not settled by this sample. The README at
the top of the repository has the full table.

## How to review

Open `index.html` in a browser. For each product, compare the entered values with the
label photo:

- **1, Error**: at least one value differs from the label. Click every value that differs
  first; Error needs at least one.
- **2, Matches**: every value the label shows agrees with the entry.
- **3, Can't tell**: no readable label, or the label of another version of the product.

Round the entry the way the label prints it: if the label says 5,0 g, an entry of 5
matches and 5.4 differs. A label that prints <0,5 g or 0 g matches any entry below that.
Energy counts in kcal (in kJ only when no kcal was entered). A value the label does not
show, or one the entry leaves empty, is not an error.

Backspace goes back, Z switches the photo between fit and full size. Verdicts stay in the
browser until "Download verdicts" saves them as `stage2-2026-12-20-verdicts.json`, which
goes into this folder.

## Data

`stage2-sample.js` and `stage2-lists.json` contain data from [Open Food Facts](https://world.openfoodfacts.org),
available under the [Open Database License (ODbL)](https://opendatacommons.org/licenses/odbl/1-0/), and are
released under the ODbL. The review page loads the label photos from Open Food Facts; they are
by its contributors and available under [CC BY-SA](https://creativecommons.org/licenses/by-sa/3.0/).
