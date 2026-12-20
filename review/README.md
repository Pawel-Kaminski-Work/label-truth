# Review

Hand-checked verdicts are the only ground truth in this project: the label photo decides,
never the entered value and never an Open Food Facts tag.

## Stage 2 sample

`stage2-sample.js` holds 100 products from the export of 20 Dec 2026, drawn at random by
`python -m label_truth.model.sample` (seed 20261220) from four lists of the same snapshot:

| List | Drawn | What it answers |
|---|---|---|
| Stage 1 rules, entries Open Food Facts does not tag | 30 | how many of the untagged flags are real errors |
| Stage 1 rules, entries Open Food Facts tags | 10 | an anchor for the tagged ones |
| Model, top K | 30 | how many of the model's flags are real errors |
| Category-median rule, top K | 30 | the same for the simple rival |

K is the number of products the stage 1 rules flag in the snapshot (7,252), so all three
methods flag the same number. Only products with a nutrition photo are drawn.
`stage2-lists.json` records the lists, their sizes and what each method saw in every
drawn product. The review page does not load it, so the reviewer never sees which list a
product came from.

With 30 verdicts per list, a share is known to about ±15–18 percentage points (95%). One
method is called better than another only when the interval of the difference excludes
zero.

## How to review

Open `index.html` in a browser. For each product, compare the entered values with the
label photo:

- **1, Error**: at least one value differs from the label by more than the label's own
  rounding. Click the values that differ; it helps later, but the verdict is what counts.
- **2, Matches**: every value the label shows agrees with the entry.
- **3, Can't tell**: no readable label, or the label of another version of the product.

Backspace goes back, Z switches the photo between fit and full size. Verdicts stay in the
browser until "Download verdicts" saves them as `stage2-2026-12-20-verdicts.json`, which
goes into this folder.
