"""Read a receipt or shelf photo with a vision model and turn it into items.

Two interchangeable providers do the reading:

  * OllamaProvider  - a local vision model through Ollama (the default; free,
                      nothing leaves your machine)
  * ClaudeProvider  - Claude through the Anthropic API (optional; only used
                      when ANTHROPIC_API_KEY is set)

Both take the same input (image bytes plus the items you already have), use
the same prompts and the same output schema, and return a validated
`Extraction`. That is what lets the eval runner compare them fairly.

Pick the provider for the app with environment variables:

    EXTRACTOR_PROVIDER=ollama | claude        (default: ollama)
    OLLAMA_MODEL=qwen3-vl:8b-instruct         OLLAMA_HOST=http://localhost:11434
    CLAUDE_MODEL=claude-opus-5-5              ANTHROPIC_API_KEY=...

This module knows nothing about FastAPI or the database, so the API, the eval
runner (evals/run_eval.py) and the tests can all call it directly.
"""

from __future__ import annotations

import base64
import json
import os
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from typing import Any, Literal, Protocol

from pydantic import BaseModel, Field, ValidationError

DEFAULT_PROVIDER = "ollama"
DEFAULT_OLLAMA_MODEL = "qwen3-vl:8b-instruct"
DEFAULT_OLLAMA_HOST = "http://localhost:11434"
DEFAULT_CLAUDE_MODEL = "claude-opus-5-5"
DEFAULT_EFFORT = "medium"  # Claude only
DEFAULT_PROMPT = "v2"

SUPPORTED_MEDIA_TYPES = {"image/jpeg", "image/png", "image/webp", "image/gif"}
MAX_IMAGE_BYTES = 5 * 1024 * 1024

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
    """The model could not produce a usable answer (refusal, cut off, not running...)."""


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


def check_image(image: bytes, media_type: str) -> None:
    if media_type not in SUPPORTED_MEDIA_TYPES:
        raise ValueError(f"Unsupported image type {media_type}")
    if len(image) > MAX_IMAGE_BYTES:
        raise ValueError("Image is larger than 5 MB")


def keep_known_ids(result: Extraction, existing_items: list[dict]) -> Extraction:
    """Never trust an id we did not offer: unknown ids become None."""
    valid_ids = {i["id"] for i in existing_items}
    for item in result.items:
        if item.matched_item_id not in valid_ids:
            item.matched_item_id = None
    return result


# ---------------------------------------------------------------------------
# The provider interface
# ---------------------------------------------------------------------------


class Usage(BaseModel):
    input_tokens: int = 0
    output_tokens: int = 0


class Provider(Protocol):
    name: str  # "ollama" or "claude"
    model: str

    def available(self) -> tuple[bool, str]:
        """(True, "") if it can be used now, else (False, how to fix it)."""

    def extract(
        self,
        image: bytes,
        media_type: str,
        existing_items: list[dict],
        *,
        kind: Kind = "receipt",
        prompt_version: str = DEFAULT_PROMPT,
        on_usage: Callable[[Usage], None] | None = None,
    ) -> Extraction:
        """Read the photo. Raises ExtractionError if the model can't answer."""


# ---------------------------------------------------------------------------
# Ollama (local, default)
# ---------------------------------------------------------------------------


class OllamaProvider:
    name = "ollama"

    def __init__(self, model: str | None = None, host: str | None = None, timeout: float = 300):
        self.model = model or os.environ.get("OLLAMA_MODEL") or DEFAULT_OLLAMA_MODEL
        self.host = (host or os.environ.get("OLLAMA_HOST") or DEFAULT_OLLAMA_HOST).rstrip("/")
        self.timeout = timeout

    def _request(self, path: str, payload: dict | None = None, timeout: float = 5) -> dict:
        data = json.dumps(payload).encode() if payload is not None else None
        req = urllib.request.Request(
            self.host + path, data=data, headers={"Content-Type": "application/json"}
        )
        with urllib.request.urlopen(req, timeout=timeout) as res:
            return json.loads(res.read())

    def available(self) -> tuple[bool, str]:
        try:
            tags = self._request("/api/tags")
        except (urllib.error.URLError, OSError):
            return False, (
                f"連唔到本地 Ollama（{self.host}）。未裝就 brew install ollama，"
                "然後 ollama serve（或者開 Ollama app）。"
            )
        names = {m.get("name") for m in tags.get("models", [])}
        if self.model not in names and f"{self.model}:latest" not in names:
            return False, f"Ollama 未有 {self.model} 呢個 model，跑 ollama pull {self.model} 下載先。"
        return True, ""

    def extract(self, image, media_type, existing_items, *, kind="receipt",
                prompt_version=DEFAULT_PROMPT, on_usage=None) -> Extraction:
        check_image(image, media_type)
        payload = {
            "model": self.model,
            "stream": False,
            "format": Extraction.model_json_schema(),  # Ollama structured outputs
            "options": {"temperature": 0},  # same photo -> same answer, for evals
            "messages": [
                {
                    "role": "user",
                    "content": build_prompt(prompt_version, kind, existing_items),
                    "images": [base64.standard_b64encode(image).decode("ascii")],
                }
            ],
        }
        try:
            res = self._request("/api/chat", payload, timeout=self.timeout)
        except urllib.error.HTTPError as e:
            raise ExtractionError(f"Ollama error {e.code}: {e.read()[:200]!r}") from e
        except (urllib.error.URLError, OSError) as e:
            raise ExtractionError(f"Could not reach Ollama at {self.host}: {e}") from e

        if on_usage is not None:
            on_usage(Usage(input_tokens=res.get("prompt_eval_count", 0),
                           output_tokens=res.get("eval_count", 0)))
        if res.get("done_reason") == "length":
            raise ExtractionError("The answer was cut off (too many items?)")
        try:
            result = Extraction.model_validate_json(res["message"]["content"])
        except (KeyError, ValidationError) as e:
            raise ExtractionError("The model's answer did not match the expected format") from e
        return keep_known_ids(result, existing_items)


# ---------------------------------------------------------------------------
# Claude (optional)
# ---------------------------------------------------------------------------


class ClaudeProvider:
    name = "claude"

    def __init__(self, model: str | None = None, effort: str | None = None, client=None):
        self.model = model or os.environ.get("CLAUDE_MODEL") or DEFAULT_CLAUDE_MODEL
        self.effort = effort or DEFAULT_EFFORT
        self._client = client

    def available(self) -> tuple[bool, str]:
        # Only ever check that the key is set; never read or log its value.
        if self._client is not None or os.environ.get("ANTHROPIC_API_KEY"):
            return True, ""
        return False, (
            "未設定 ANTHROPIC_API_KEY，所以唔會 call Claude。"
            "想用 Claude 就喺 platform.claude.com 開 key，export ANTHROPIC_API_KEY=... 再起過。"
        )

    def extract(self, image, media_type, existing_items, *, kind="receipt",
                prompt_version=DEFAULT_PROMPT, on_usage=None) -> Extraction:
        check_image(image, media_type)
        import anthropic  # only needed when Claude is actually used

        client = self._client or anthropic.Anthropic()  # reads ANTHROPIC_API_KEY
        response = client.beta.messages.parse(
            model=self.model,
            max_tokens=16000,
            output_config={"effort": self.effort},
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
        usage = getattr(response, "usage", None)
        if on_usage is not None and usage is not None:
            on_usage(Usage(input_tokens=getattr(usage, "input_tokens", 0) or 0,
                           output_tokens=getattr(usage, "output_tokens", 0) or 0))
        if response.stop_reason == "refusal":
            raise ExtractionError("Claude declined to read this image")
        if response.stop_reason == "max_tokens":
            raise ExtractionError("The answer was cut off (too many items?)")
        if response.parsed_output is None:
            raise ExtractionError("Claude's answer did not match the expected format")
        return keep_known_ids(response.parsed_output, existing_items)


# ---------------------------------------------------------------------------
# Choosing a provider
# ---------------------------------------------------------------------------

PROVIDERS = {"ollama": OllamaProvider, "claude": ClaudeProvider}


def get_provider(name: str | None = None, model: str | None = None, **kwargs) -> Provider:
    name = name or os.environ.get("EXTRACTOR_PROVIDER") or DEFAULT_PROVIDER
    if name not in PROVIDERS:
        raise ValueError(f"Unknown provider {name!r}; choose from {sorted(PROVIDERS)}")
    return PROVIDERS[name](model=model, **kwargs)


def guess_provider(model: str) -> str:
    """'claude-opus-5-5' -> claude, anything else (e.g. 'qwen3-vl:8b') -> ollama."""
    return "claude" if model.startswith("claude") else "ollama"
