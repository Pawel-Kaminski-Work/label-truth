# Label Truth

**Does the product data match the label?**

Label Truth checks product data from [Open Food Facts](https://world.openfoodfacts.org) against what the label actually says. A nightly pipeline pulls new and changed products and flags values that look wrong. An open-weight vision model then reads the nutrition table from the label photo. When the model is confident, the fix goes through on its own. When it is not, the product goes to a person.

> **Status: stage 0 of 4 (setup).** Nothing runs yet. Follow the stages below.

## Why

Every company that keeps product master data has the same problem: values typed in from a supplier's email do not match the product. Good automation knows its limits. When it is confident it should handle the case end to end, and when it is not it should say so and hand the case to a person. Success is measured by how much work actually disappears, not by how good the demo looks.

## Stages

| Stage | What you will see |
|---|---|
| 1. Ingest and data layers | A page refreshed every night, showing how many products have internally inconsistent values |
| 2. Machine learning on numbers | A model that flags implausible values, compared honestly with a simple rule |
| 3. Vision model with a confidence gate | The label photo, the model's reading, its confidence and the decision. The error rate is measured on a hand-checked sample and shown with its sample size |
| 4. Power BI | A semantic model on the gold layer, with row-level security by country |

## Data and licences

Contains data from [Open Food Facts](https://world.openfoodfacts.org), available under the [Open Database License (ODbL)](https://opendatacommons.org/licenses/odbl/1.0/). Product images are by Open Food Facts contributors and are available under [CC BY-SA](https://creativecommons.org/licenses/by-sa/3.0/).

This repository holds code only. Data is downloaded at run time. Any derived database that this project publishes is released under the ODbL.

The code is released under the [MIT licence](LICENSE).

## Author

Paweł Kamiński · [LinkedIn](https://www.linkedin.com/in/pawe%C5%82-kami%C5%84ski-80b163166/)
