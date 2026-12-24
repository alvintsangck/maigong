# Receipt reading eval

This eval measures how well a model lists the products in a photo, so that a change of prompt, model or provider can be judged by numbers instead of by trying a couple of photos.

It has two parts: photos with hand-written correct answers, and a script that scores a model against them.

## Run it

```bash
uv run python -m evals.run_eval --dry-run    # no model needed, shows what a report looks like
uv run python -m evals.run_eval              # the app's default model
uv run python -m evals.run_eval --help       # comparing models or prompts, re-scoring, filtering
```

A real run needs Ollama and the model, as set up in the [main README](../README.md#run-it).

## Why it works this way

- **Answers are written by hand.** What counts as correct depends on your household. Is "noodles 5PK x3" 3 packs or 15? A model cannot know, so you decide and write it down.
- **Each case has a fixed list of items already at home.** The app needs more than "this is rice". It needs to know that this is the "米" you already track. Fixing the list makes results repeatable.
- **Name matching is strict.** Loose matching, such as "contains this word", quietly inflates scores. Accepted names go in `aliases` instead.
- **Scoring does not reuse the app's matching code.** If both shared a bug, the eval could not catch it.
- **Prompts are versioned.** Add a new version instead of editing an old one, so the two can be compared on the same cases.

## Reading a report

| Metric | Question it answers |
| --- | --- |
| Precision | How many of the listed products are real? Low means it invents things. |
| Recall | How many of the products in the photo did it find? Low means it misses things. |
| F1 | Precision and recall combined into one number. |
| Quantity, unit and link | Of the products it found, how many have the right quantity, the right unit and the right existing item? |

Quantity, unit and link only cover products that were found, so 100% means little when recall is low. Counts are added up over all cases before dividing, so long receipts weigh more.

**The v2 prompt's score is inflated.** Two of its examples, "廁紙 10卷裝 x2" and "JASMINE RICE 8KG", overlap with cases 001 and 002, so it had seen part of the test. Its rise in quantity accuracy from 77% to 92% is not proof of improvement. See the [report](reports/2026-12-20-qwen3-vl-8b-v1-v2.md).

**v3 is the app's default.** It drops the overlapping examples and was tested on the receipts in [`holdout/`](holdout/), which were not looked at while writing it. Quantities improved but units got slightly worse. See the [results](RESULTS-v3.md).

**Rules in code then fixed most pack sizes.** They were written after seeing the mistakes on `holdout/`, so they were tested on new receipts in [`holdout2/`](holdout2/). A later rule for weights was tested on [`holdout3/`](holdout3/) for the same reason. See the [results](RESULTS-receipt-rules.md).

## Add your own receipts

The sample images are computer-drawn and very clean, so real photos are the more useful test.

1. Create a folder such as `evals/private/010_wellcome_dec/`.
2. Add the photo as `image.jpg`, `image.png` or `image.webp`, up to 5 MB.
3. Copy an `expected.json` from [`cases/`](cases/) and edit it using the table below. List **every** product in the photo, not only the ones the model finds.
4. Check that the labels load: `uv run python -m evals.run_eval --cases evals/private --dry-run`
5. Run it for real without `--dry-run`, then read the Details section of the report.

| Field | Meaning |
| --- | --- |
| `kind` | `receipt` (quantity bought) or `shelf` (quantity visible) |
| `existing_items` | What was already at home. Ids can be any unique numbers. |
| `aliases`, `unit_aliases` | Other names and units to accept, such as English names and receipt abbreviations |
| `matches` | Name of the existing item this is, or `null` for a new product |
| `optional` | `true` if the photo is genuinely unclear, so missing it is not penalised |

**Privacy:** receipts can show member numbers, card digits and addresses. Keep real ones in `evals/private/`, which git ignores. `evals/cases/` is committed, so cover those details before putting a receipt there.

Tips:

- **Variety beats volume.** 10 to 20 different kinds of photo (creased, tilted, handwritten, Chinese, English, a fridge) teach you more than 50 receipts from one supermarket.
- **A mistake may be in the label.** Check the label first. After fixing it, use `--rescore` to score the saved answers again without calling the model.
- **Hold some cases back.** Do not look at them while changing a prompt, then use them at the end to check that the improvement is real. The `holdout` folders did this, and their mistakes are now known. Once you tune a prompt on its mistakes, you need new held-out receipts.
- **Vary the items already at home.** The same photo and prompt can give a different quantity when that list changes.
