# Linking new products to the wrong item (2026-12-24)

**Conclusion: leaving categories out of the prompt did not help, so it was not adopted. The app now warns when the linked names look unrelated.** The warning caught 4 of 5 wrong links.

The model sometimes links a new product to an existing item of a similar kind, such as glass noodles (粉絲) to vinegar (醋). Accepting that adds the quantity to the wrong stock. All runs used local `qwen3-vl:8b-instruct`, temperature 0, prompt v3.

## Tried and dropped: no categories in the prompt

A first test on one receipt, with every category set to `null`, stopped the wrong link. Removing the category field altogether did not hold up:

| 3 new receipts in `holdout4` | With categories | Without |
| --- | --- | --- |
| Linked to the right item | 79% (11/14) | 79% (11/14) |
| Quantity | 86% (12/14) | 86% (12/14) |
| Unit | 93% (13/14) | 93% (13/14) |

Both versions made exactly the same mistakes there. On the older receipts, glass noodles were still linked to vinegar, soy sauce lost its correct link, and one bleach quantity became wrong.

The `holdout4` answers were committed before the model saw those images. Most of its products are new, next to existing items of a similar kind, so it is deliberately harder than a usual receipt.

## Added: a warning on the review screen

A link is flagged when the two names share no Chinese character and no English word. Checked against the answers for all 15 images:

| Links the model made | Warned | Not warned |
| --- | --- | --- |
| Wrong (5) | 4 | 1 |
| Right (34) | 2 | 32 |

- Missed: foil (錫紙) linked to cling film (保鮮紙), because both contain 紙.
- False alarms: 生抽 linked to 豉油, twice. They are the same product under two names, so checking costs a glance.

The wrong links come from only two of the sets, so this is a small sample.

## Also found on `holdout4`

Lengths are read as quantities: foil 10M became 10, and dental floss 50M x3 became 150. The weight rule covers grams and litres but not metres.
