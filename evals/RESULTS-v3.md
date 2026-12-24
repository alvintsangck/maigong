# Receipt prompt v2 and v3 results (2026-12-21)

**Conclusion: the app now uses `v3` by default. This is a trade-off, not an improvement across the board.** On held-out receipts, quantity accuracy rose from 50% to 71%, but unit accuracy fell from 86% to 79%, a difference of one product. The condition set beforehand for switching was that no metric gets worse, and v3 **did not meet it**.

It became the default anyway because a wrong quantity (2 eggs instead of 20) matters more than a wrong unit word ("支" instead of "罐"), and both can be corrected on the review screen before stock is updated. `v2` is kept for comparison.

Both versions ran on local `qwen3-vl:8b-instruct` through Ollama, with temperature 0 and the same JSON schema. Each set has only 3 clean synthetic images (13 and 14 products), so one mistake is worth about 7 percentage points. Treat the results as a rough guide.

## Original cases (`evals/cases`, seen while tuning v3)

| Metric | v2 | v3 |
| --- | --- | --- |
| F1 | 96% | 96% |
| Precision | 93% | 93% |
| Recall | 100% | 100% |
| Quantity | 92% (12/13) | 100% (13/13) |
| Unit | 92% (12/13) | 100% (13/13) |
| Linked to the right item | 100% | 100% |

Remaining mistakes:

- v2: listed a plastic bag as a product, gave soy sauce in "瓶" instead of "支", and read 3 packs of instant noodles instead of 15.
- v3: listed a plastic bag as a product. Several wordings, including a stronger rule about shopping bags, did not fix it.

**v2's score on this set may be too high.** Two examples in its prompt match receipt lines in `evals/cases`: "廁紙 10卷裝 x2 → 20 卷" (001) and "JASMINE RICE 8KG → 米" (002). v2 keeps its original text for comparison.

## Held-out receipts (`evals/holdout`, not seen while tuning)

The correct answers were written before any model saw the images. Once v3 was final, each version ran once. Neither the answers nor the prompt changed after that.

| Metric | v2 | v3 |
| --- | --- | --- |
| F1 | 100% | 100% |
| Precision | 100% | 100% |
| Recall | 100% | 100% |
| Quantity | 50% (7/14) | 71% (10/14) |
| Unit | 86% (12/14) | 79% (11/14) |
| Linked to the right item | 100% | 100% |

| Product (correct answer) | v2 | v3 |
| --- | --- | --- |
| Face masks (30 個) | 1 個 ✗ | 1 個 ✗ |
| Orange juice (2 支) | 2 瓶 ✗ | ✓ |
| Canned tuna (8 罐) | 2 罐 ✗ | 2 罐 ✗ |
| Coffee capsules (40 粒) | 4 個 ✗ | 4 盒 ✗ |
| Beer (12 罐) | 2 罐 ✗ | 12 支 ✗ (right quantity, wrong unit) |
| Sugar (2 kg) | 1 kg ✗ | ✓ |
| Light bulbs (6 個) | 3 個 ✗ | ✓ |
| Bin bags (60 個) | 2 包 ✗ | 2 包 ✗ |

So v3 still does not multiply pack sizes reliably. Neither version listed this set's shopping bag or discount lines as products.

The longer list of existing items used while tuning v3 included toothpaste, pasta and tuna, which also appear in the held-out set. The images used at that point were still the original cases, and the prompt does not mention these products.

## Why eggs "10PC x2" sometimes came out as 2

`/receipts/scan` sends every item in the database, while the eval sends the fixed list in each case. With the same image and the same v2 prompt, changing only that list changes the answer. This was confirmed with a real server over HTTP and a temporary SQLite database:

| Existing items | v2 | v3 |
| --- | --- | --- |
| None | 2 個 ✗ | 20 個 |
| Rice, eggs | 2 隻 ✗ | 20 隻 |
| Same as case 002 (5 items) | 20 隻 | 20 隻 |
| 11 items (those 5 plus 6 common products) | 2 隻 ✗ | 20 隻 |

The 11-item run with v3 also went through `/receipts/apply`, and the temporary database ended up with 20 eggs. An eval with only one list can therefore miss this problem. The list used when the wrong answer of 2 was first seen was not recorded, so it is not confirmed that this is exactly the same situation.

## Run it again

```bash
uv run python -m evals.run_eval --config v2=qwen3-vl:8b-instruct,v2 --config v3=qwen3-vl:8b-instruct,v3
uv run python -m evals.run_eval --cases evals/holdout --config v2=qwen3-vl:8b-instruct,v2 --config v3=qwen3-vl:8b-instruct,v3
```

If the prompt is later changed based on the held-out mistakes, these 3 images are no longer held out. New ones are needed before reporting results again.
