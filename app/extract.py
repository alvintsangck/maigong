"""Read a receipt or shelf photo with Claude and turn it into a list of items.

This module is deliberately independent of FastAPI and the database: it takes
image bytes plus a plain list of the items you already have, and returns a
validated `Extraction`. That makes it easy to call from the API, from the eval
runner (evals/run_eval.py) and from tests with a fake client.
"""

from __future__ import annotations

import base64
import json
import os
from collections.abc import Callable
from typing import Any, Literal

import anthropic
from pydantic import BaseModel, Field

DEFAULT_MODEL = "claude-opus-5-5"
DEFAULT_EFFORT = "medium"
DEFAULT_PROMPT = "v2"

SUPPORTED_MEDIA_TYPES = {"image/jpeg", "image/png", "image/webp", "image/gif"}
MAX_IMAGE_BYTES = 5 * 1024 * 1024  # the API's per-image limit for base64 images

Kind = Literal["receipt", "shelf"]


# ---------------------------------------------------------------------------
# Output schema. Sent to Claude as a JSON schema via structured outputs, so the
# reply always parses into these classes.
# ---------------------------------------------------------------------------


class ExtractedItem(BaseModel):
    name: str = Field(description="Short everyday name of the product, in the language shown")
    quantity: float = Field(description="How many units (receipt: bought; shelf: seen)")
    unit: str = Field(description="Unit for quantity, e.g. kg, 卷, 隻, 支, 盒, 件")
    matched_item_id: int | None = Field(
        description="id of the existing inventory item this is, or null if it is new"
    )
    source_text: str = Field(description="The receipt line or what you saw, copied as-is")


class Extraction(BaseModel):
    items: list[ExtractedItem]


class ExtractionError(RuntimeError):
    """Claude could not produce a usable answer (refusal, cut off, bad image...)."""


# ---------------------------------------------------------------------------
# Prompts. Keep every version you evaluate here, so `run_eval.py --config`
# can compare them on the same golden set. Change a prompt -> add a new key.
# ---------------------------------------------------------------------------

PROMPTS: dict[str, str] = {
    # Baseline: says what we want and little else.
    "v1": """\
You help a family keep track of what is in their home.
Look at the photo and list the products in it.

Photo type: {kind_description}

Existing inventory items (JSON):
{existing_items}

For each product give its name, quantity and unit, and matched_item_id if it is
one of the existing items, otherwise null.""",
    # More explicit rules, written after looking at v1's mistakes in the eval.
    "v2": """\
You help a family in Hong Kong keep track of what is in their home.
Look at the photo and list the household products in it.

Photo type: {kind_description}

Existing inventory items (JSON):
{existing_items}

Rules:
- Only list products. Skip totals, subtotals, discounts, payment lines, change,
  points, plastic bag levies and shop details.
- quantity is the total number of the item's own unit. If a line says a pack
  size and a count (e.g. "廁紙 10卷裝 x2"), multiply: 20 卷.
- If the product is one of the existing items, set matched_item_id to that
  item's id and use that item's unit when you can convert to it. Match by
  meaning, not spelling: "JASMINE RICE 8KG" is the existing item "米".
- If it is not an existing item, set matched_item_id to null and give a short
  everyday name (e.g. "牛奶", not the brand and size).
- Weights: use kg for rice, flour and similar; use the number of packs or
  bottles for everything else unless the existing item says otherwise.
- If you cannot read a line, leave it out rather than guess.
- source_text: copy the receipt line (or describe what you saw on the shelf).""",
}

KIND_DESCRIPTIONS = {
    "receipt": "a shop receipt. Quantities are what was bought.",
    "shelf": "a photo of a shelf, cupboard or fridge. Quantities are what you can count in the photo.",
}


def build_prompt(prompt_version: str, kind: Kind, existing_items: list[dict]) -> str:
    if prompt_version not in PROMPTS:
        raise ValueError(f"Unknown prompt {prompt_version!r}; choose from {sorted(PROMPTS)}")
    slim = [
        {"id": i["id"], "name": i["name"], "unit": i.get("unit"), "category": i.get("category")}
        for i in existing_items
    ]
    return PROMPTS[prompt_version].format(
        kind_description=KIND_DESCRIPTIONS[kind],
        existing_items=json.dumps(slim, ensure_ascii=False, indent=1) if slim else "[] (none yet)",
    )


def api_key_configured() -> bool:
    """We only make live calls when ANTHROPIC_API_KEY is set. Never log its value."""
    return bool(os.environ.get("ANTHROPIC_API_KEY"))


MISSING_KEY_HELP = (
    "未設定 ANTHROPIC_API_KEY，所以唔會 call Claude。"
    "喺 Claude Console (platform.claude.com) 開一條 API key，"
    "然後喺起 server 嘅 terminal 度 export ANTHROPIC_API_KEY=你條key 再起過。"
)


def extract_items(
    image: bytes,
    media_type: str,
    existing_items: list[dict],
    *,
    kind: Kind = "receipt",
    model: str = DEFAULT_MODEL,
    prompt_version: str = DEFAULT_PROMPT,
    effort: str = DEFAULT_EFFORT,
    client: anthropic.Anthropic | None = None,
    on_usage: Callable[[Any], None] | None = None,
) -> Extraction:
    """Ask Claude to read the photo. Returns items with `matched_item_id`
    already checked against `existing_items` (unknown ids become None).

    `on_usage`, if given, is called with the response's token usage (the eval
    runner uses it to report cost)."""
    if media_type not in SUPPORTED_MEDIA_TYPES:
        raise ValueError(f"Unsupported image type {media_type}")
    if len(image) > MAX_IMAGE_BYTES:
        raise ValueError("Image is larger than 5 MB")

    client = client or anthropic.Anthropic()  # reads ANTHROPIC_API_KEY from the environment
    response = client.beta.messages.parse(
        model=model,
        max_tokens=16000,
        output_config={"effort": effort},
        output_format=Extraction,
        # If a safety classifier declines, let the API retry on a suitable model.
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
        messages=[
            {
                "role": "user",
                "content": [
                    {
                        "type": "image",
                        "source": {
                            "type": "base64",
                            "media_type": media_type,
                            "data": base64.standard_b64encode(image).decode("ascii"),
                        },
                    },
                    {"type": "text", "text": build_prompt(prompt_version, kind, existing_items)},
                ],
            }
        ],
    )

    if on_usage is not None:
        on_usage(getattr(response, "usage", None))
    if response.stop_reason == "refusal":
        raise ExtractionError("Claude declined to read this image")
    if response.stop_reason == "max_tokens":
        raise ExtractionError("The answer was cut off (too many items?)")
    result = response.parsed_output
    if result is None:
        raise ExtractionError("Claude's answer did not match the expected format")

    # Never trust an id we did not offer.
    valid_ids = {i["id"] for i in existing_items}
    for item in result.items:
        if item.matched_item_id not in valid_ids:
            item.matched_item_id = None
    return result
