# Receipt rules results (2026-12-24)

**Conclusion: fixed rules in code now correct pack sizes and drop carrier bags.** On three new receipts, quantity accuracy rose from 62% to 85%. Prompt v3 is unchanged.

The model copies receipt lines well ("TUNA CHUNKS 4PK   2") but multiplies them unreliably. So [`receipt_rules.py`](../app/receipt_rules.py) works out the quantity from the copied line.

Both versions ran on local `qwen3-vl:8b-instruct`, temperature 0. The model copied the same product lines in both runs, so the differences come from the rules.

| Set | Precision | Quantity | Unit |
| --- | --- | --- | --- |
| `cases` (3 images, 13 products) | 93% → 100% | 100% → 100% | 100% → 100% |
| `holdout` (3 images, 14 products) | 100% → 100% | 71% → 100% (14/14) | 79% → 100% (14/14) |
| `holdout2` (3 images, 14 products) | 93% → 93% | 62% (8/13) → 85% (11/13) | 85% → 85% (11/13) |

Recall did not change: 100%, 100% and 93%.

**Only `holdout2` is a fair test.** The mistakes on `holdout` were already known when the rules were written. The `holdout2` answers and the rules were both committed before any model saw those images, and neither changed afterwards. They were still written by the same author as the rules, and one product is worth about 7 points.

## What was still wrong on `holdout2`

| Product (correct answer) | Before | After |
| --- | --- | --- |
| Corn flakes 500G x2 (2 盒) | 1000 克 | 1000 克 |
| Rice vermicelli 400G x3 (3 包) | 1200 克 | 1200 克 |
| Razors 2'S x2 (4 把) | not matched | not matched |

- The first two multiply the weight instead of counting packs. The section on weights below fixes this.
- The razors were found with quantity 4, but named 剃須刀, which is missing from the accepted names. The label was left as it was so the score stays untouched by hindsight.

## Weights read as quantities (added later the same day)

The model sometimes answered with the total weight: 1000 克 for two 500 g boxes. A second rule now treats a printed weight or volume as the product's size and counts packs. Items tracked in kg, and new products sold by the kilogram, still use kg.

| Set | Quantity | Unit |
| --- | --- | --- |
| `cases` and `holdout` | 100% → 100% | 100% → 100% |
| `holdout2` | 85% (11/13) → 100% (13/13) | 85% (11/13) → 100% (13/13) |
| `holdout3` (3 new images, 15 products) | 79% (11/14) → 100% (14/14) | 79% (11/14) → 93% (13/14) |

Precision and recall did not change: 100% on the first two sets, 93% on the others.

`holdout3` is the fair test this time. Its answers and the rule were committed before the model ran on it, and neither changed afterwards. `holdout2` contains the mistakes that led to the rule.

Still wrong on `holdout3`, and not something these rules can fix:

- Glass noodles (粉絲) were linked to the existing item vinegar (醋), so they also got its unit, 支. Accepting that suggestion would add 4 to the vinegar stock.
- Brown sugar was named 砂糖 (white sugar) instead of 黃糖.

## Run it again

```bash
uv run python -m evals.run_eval --cases evals/holdout2
uv run python -m evals.run_eval --cases evals/holdout3
```

For the "before" numbers, run the same command with this folder's cases and the code from commit `bd3f0cd` (`holdout2`) or `3277298` (`holdout3`).
