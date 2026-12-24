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

## What is still wrong on `holdout2`

| Product (correct answer) | Before | After |
| --- | --- | --- |
| Corn flakes 500G x2 (2 盒) | 1000 克 | 1000 克 |
| Rice vermicelli 400G x3 (3 包) | 1200 克 | 1200 克 |
| Razors 2'S x2 (4 把) | not matched | not matched |

- The first two multiply the weight instead of counting packs. The rules leave weights alone.
- The razors were found with quantity 4, but named 剃須刀, which is missing from the accepted names. The label was left as it was so the score stays untouched by hindsight.

## Run it again

```bash
uv run python -m evals.run_eval --cases evals/holdout2
```

For the "before" numbers, run the same command with the code from commit `bd3f0cd` and this folder's cases.
