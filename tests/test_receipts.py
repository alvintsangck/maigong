"""Photo scanning: model calls are always faked, so no Ollama, model or API key is needed."""

import json
from types import SimpleNamespace

import pytest

from app import extract
from app.extract import ExtractedItem, Extraction
from app.main import app, get_extractor

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32  # contents don't matter to the fake


def item(client, **kw):
    r = client.post("/items", json=kw)
    assert r.status_code == 201, r.text
    return r.json()


@pytest.fixture
def fake_extractor():
    """Install a fake extractor; the test sets `.result` and can inspect `.calls`."""

    class Fake:
        result = Extraction(items=[])
        calls: list = []

        def __call__(self, image, media_type, existing, *, kind):
            self.calls.append({"media_type": media_type, "existing": existing, "kind": kind})
            return self.result

    fake = Fake()
    app.dependency_overrides[get_extractor] = lambda: fake
    yield fake
    app.dependency_overrides.pop(get_extractor, None)


def scan(client, kind="receipt", content_type="image/png"):
    return client.post(
        "/receipts/scan",
        files={"file": ("r.png", PNG, content_type)},
        data={"kind": kind},
    )


def test_scan_explains_when_ollama_not_running(client, monkeypatch):
    monkeypatch.delenv("EXTRACTOR_PROVIDER", raising=False)
    monkeypatch.setenv("OLLAMA_HOST", "http://127.0.0.1:9")  # nothing listens here
    r = scan(client)
    assert r.status_code == 503
    assert "Ollama" in r.json()["detail"]


def test_scan_with_claude_but_no_key_explains_setup(client, monkeypatch):
    monkeypatch.setenv("EXTRACTOR_PROVIDER", "claude")
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    r = scan(client)
    assert r.status_code == 503
    assert "ANTHROPIC_API_KEY" in r.json()["detail"]


def test_scan_proposes_changes_for_receipt(client, fake_extractor):
    rice = item(client, name="米", unit="kg", quantity=1, min_quantity=2)
    fake_extractor.result = Extraction(
        items=[
            ExtractedItem(
                name="香米",
                quantity=5,
                unit="kg",
                matched_item_id=rice["id"],
                source_text="香米 5KG",
            ),
            ExtractedItem(
                name="牛奶", quantity=2, unit="盒", matched_item_id=None, source_text="鮮奶 x2"
            ),
            # an id we never offered
            ExtractedItem(
                name="麵包", quantity=1, unit="個", matched_item_id=999, source_text="麵包"
            ),
        ]
    )
    r = scan(client)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["kind"] == "receipt"
    rice_p, milk_p, bread_p = body["proposals"]
    assert rice_p["item_id"] == rice["id"] and rice_p["mode"] == "add"
    assert rice_p["current_quantity"] == 1 and rice_p["resulting_quantity"] == 6
    assert milk_p["item_id"] is None and milk_p["resulting_quantity"] == 2
    assert bread_p["item_id"] is None

    assert fake_extractor.calls[0]["existing"][0]["name"] == "米"
    assert client.get(f"/items/{rice['id']}").json()["quantity"] == 1


def test_scan_matches_by_name_when_claude_gives_no_id(client, fake_extractor):
    tp = item(client, name="廁紙", unit="卷", quantity=3)
    fake_extractor.result = Extraction(
        items=[
            ExtractedItem(
                name="廁紙", quantity=10, unit="卷", matched_item_id=None, source_text="廁紙10卷"
            )
        ]
    )
    p = scan(client).json()["proposals"][0]
    assert p["item_id"] == tp["id"] and p["resulting_quantity"] == 13


@pytest.mark.parametrize(
    "read_name, existing, differs",
    [
        ("粉絲", "醋", True),
        ("Vermicelli", "醋", True),
        ("泰國香米", "米", False),
        ("Brown Rice", "rice", False),
        # the same thing under another name also asks the user to check
        ("生抽", "豉油", True),
    ],
)
def test_scan_flags_links_between_unlike_names(
    client, fake_extractor, read_name, existing, differs
):
    known = item(client, name=existing, unit="支", quantity=1)
    fake_extractor.result = Extraction(
        items=[
            ExtractedItem(
                name=read_name, quantity=4, unit="包", matched_item_id=known["id"], source_text="x"
            ),
            ExtractedItem(
                name="牙籤", quantity=1, unit="盒", matched_item_id=None, source_text="牙籤"
            ),
        ]
    )
    linked, new = scan(client).json()["proposals"]
    assert linked["name_differs"] is differs
    assert new["name_differs"] is False


def test_shelf_scan_sets_counts(client, fake_extractor):
    eggs = item(client, name="雞蛋", unit="隻", quantity=10)
    fake_extractor.result = Extraction(
        items=[
            ExtractedItem(
                name="雞蛋", quantity=4, unit="隻", matched_item_id=eggs["id"], source_text="4 eggs"
            )
        ]
    )
    p = scan(client, kind="shelf").json()["proposals"][0]
    assert p["mode"] == "set" and p["resulting_quantity"] == 4
    assert fake_extractor.calls[0]["kind"] == "shelf"


def test_scan_rejects_non_image(client, fake_extractor):
    assert scan(client, content_type="application/pdf").status_code == 415


def test_scan_reports_extraction_error(client):
    def failing(*a, **kw):
        raise extract.ExtractionError("Claude declined to read this image")

    app.dependency_overrides[get_extractor] = lambda: failing
    try:
        r = scan(client)
    finally:
        app.dependency_overrides.pop(get_extractor, None)
    assert r.status_code == 422 and "declined" in r.json()["detail"]


def test_apply_adds_creates_and_sets(client):
    rice = item(client, name="米", unit="kg", quantity=1, min_quantity=2)
    eggs = item(client, name="雞蛋", unit="隻", quantity=10)
    r = client.post(
        "/receipts/apply",
        json={
            "changes": [
                {"item_id": rice["id"], "name": "米", "quantity": 5, "unit": "kg", "mode": "add"},
                {"item_id": None, "name": "牛奶", "quantity": 2, "unit": "盒", "mode": "add"},
                {"item_id": eggs["id"], "name": "雞蛋", "quantity": 4, "unit": "隻", "mode": "set"},
            ]
        },
    )
    assert r.status_code == 200, r.text
    assert r.json()["applied"] == 3
    names = {i["name"]: i for i in client.get("/items").json()}
    assert names["米"]["quantity"] == 6 and names["米"]["is_low"] is False
    assert names["牛奶"]["quantity"] == 2 and names["牛奶"]["unit"] == "盒"
    assert names["雞蛋"]["quantity"] == 4

    rice_moves = client.get(f"/items/{rice['id']}/movements").json()
    assert rice_moves[0]["reason"] == "purchase" and rice_moves[0]["note"] == "掃描收據"
    egg_moves = client.get(f"/items/{eggs['id']}/movements").json()
    assert egg_moves[0]["delta"] == -6 and egg_moves[0]["reason"] == "adjust"


def test_apply_unknown_item_is_404_and_changes_nothing(client):
    rice = item(client, name="米", unit="kg", quantity=1)
    r = client.post(
        "/receipts/apply",
        json={
            "changes": [
                {"item_id": rice["id"], "name": "米", "quantity": 5, "mode": "add"},
                {"item_id": 999, "name": "?", "quantity": 1, "mode": "add"},
            ]
        },
    )
    assert r.status_code == 404
    assert client.get(f"/items/{rice['id']}").json()["quantity"] == 1


def test_get_provider_defaults_to_ollama(monkeypatch):
    monkeypatch.delenv("EXTRACTOR_PROVIDER", raising=False)
    monkeypatch.delenv("OLLAMA_MODEL", raising=False)
    p = extract.get_provider()
    assert p.name == "ollama" and p.model == extract.DEFAULT_OLLAMA_MODEL
    monkeypatch.setenv("EXTRACTOR_PROVIDER", "claude")
    assert extract.get_provider().name == "claude"
    assert extract.guess_provider("claude-opus-5-5") == "claude"
    assert extract.guess_provider("qwen3-vl:8b-instruct") == "ollama"


def fake_ollama(monkeypatch, reply: dict, tags: list[str] | None = None):
    """Replace OllamaProvider._request; returns the list of requests made."""
    sent = []

    def _request(self, path, payload=None, timeout=5):
        sent.append((path, payload))
        if path == "/api/tags":
            return {"models": [{"name": n} for n in (tags or [])]}
        return reply

    monkeypatch.setattr(extract.OllamaProvider, "_request", _request)
    return sent


def test_ollama_provider_builds_request_and_cleans_ids(monkeypatch):
    answer = {
        "items": [
            {
                "name": "Rice",
                "quantity": 8,
                "unit": "kg",
                "matched_item_id": 1,
                "source_text": "RICE 8KG",
            },
            {
                "name": "Salt",
                "quantity": 1,
                "unit": "pack",
                "matched_item_id": 42,
                "source_text": "SALT",
            },
        ]
    }
    sent = fake_ollama(
        monkeypatch,
        {
            "message": {"content": json.dumps(answer)},
            "prompt_eval_count": 900,
            "eval_count": 80,
            "done_reason": "stop",
        },
    )
    usage = []
    p = extract.OllamaProvider(model="qwen3-vl:8b-instruct")
    out = p.extract(
        PNG, "image/png", [{"id": 1, "name": "米", "unit": "kg"}], on_usage=usage.append
    )

    assert [i.matched_item_id for i in out.items] == [1, None]
    assert usage[0].input_tokens == 900 and usage[0].output_tokens == 80
    path, payload = sent[0]
    assert path == "/api/chat" and payload["model"] == "qwen3-vl:8b-instruct"
    assert payload["format"]["properties"]["items"]
    assert payload["options"]["temperature"] == 0
    msg = payload["messages"][0]
    assert msg["images"] and '"name": "米"' in msg["content"]


def test_ollama_provider_rejects_bad_json(monkeypatch):
    fake_ollama(monkeypatch, {"message": {"content": "sorry, I can't"}, "done_reason": "stop"})
    with pytest.raises(extract.ExtractionError):
        extract.OllamaProvider().extract(PNG, "image/png", [])


def test_ollama_available_checks_model_is_pulled(monkeypatch):
    fake_ollama(monkeypatch, {}, tags=["gemma3:12b"])
    ok, why = extract.OllamaProvider(model="qwen3-vl:8b-instruct").available()
    assert not ok and "ollama pull qwen3-vl:8b-instruct" in why
    fake_ollama(monkeypatch, {}, tags=["qwen3-vl:8b-instruct"])
    assert extract.OllamaProvider(model="qwen3-vl:8b-instruct").available() == (True, "")


class FakeClient:
    """Mimics client.beta.messages.parse just enough for ClaudeProvider."""

    def __init__(self, parsed, stop_reason="end_turn"):
        self.kwargs = None
        self._response = SimpleNamespace(
            parsed_output=parsed,
            stop_reason=stop_reason,
            usage=SimpleNamespace(input_tokens=10, output_tokens=5),
        )
        self.beta = SimpleNamespace(messages=SimpleNamespace(parse=self._parse))

    def _parse(self, **kwargs):
        self.kwargs = kwargs
        return self._response


def test_claude_provider_builds_request_and_cleans_ids():
    parsed = Extraction(
        items=[
            ExtractedItem(name="米", quantity=5, unit="kg", matched_item_id=1, source_text="米"),
            ExtractedItem(name="鹽", quantity=1, unit="包", matched_item_id=42, source_text="鹽"),
        ]
    )
    fake = FakeClient(parsed)
    out = extract.ClaudeProvider(client=fake).extract(
        PNG, "image/png", [{"id": 1, "name": "米", "unit": "kg"}], kind="receipt"
    )
    assert [i.matched_item_id for i in out.items] == [1, None]

    kw = fake.kwargs
    assert kw["model"] == extract.DEFAULT_CLAUDE_MODEL
    assert kw["output_format"] is Extraction
    assert kw["output_config"] == {"effort": extract.DEFAULT_EFFORT}
    image_block, text_block = kw["messages"][0]["content"]
    assert image_block["type"] == "image" and image_block["source"]["media_type"] == "image/png"
    assert '"name": "米"' in text_block["text"]


@pytest.mark.parametrize("stop_reason", ["refusal", "max_tokens"])
def test_claude_provider_raises_on_bad_stop(stop_reason):
    with pytest.raises(extract.ExtractionError):
        extract.ClaudeProvider(client=FakeClient(None, stop_reason)).extract(PNG, "image/png", [])


def test_claude_available_only_with_key(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    assert extract.ClaudeProvider().available()[0] is False
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-not-a-real-key")
    assert extract.ClaudeProvider().available() == (True, "")


def test_unknown_prompt_is_rejected():
    with pytest.raises(ValueError):
        extract.ClaudeProvider(client=FakeClient(None)).extract(
            PNG, "image/png", [], prompt_version="nope"
        )


def test_v3_is_the_default_prompt_and_v2_is_kept_for_comparison():
    """Trade-off behind the default: evals/RESULTS-v3.md."""
    assert extract.DEFAULT_PROMPT == "v3"
    assert "v2" in extract.PROMPTS
    text = extract.build_prompt("v3", "receipt", [{"id": 7, "name": "乳酪", "unit": "杯"}])
    assert '"id": 7' in text and "pack size x number bought" in text
