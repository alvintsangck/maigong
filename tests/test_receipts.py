"""Photo scanning: the Claude call is always faked, so no API key is needed."""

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


def test_scan_without_key_explains_setup(client, monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    r = scan(client)
    assert r.status_code == 503
    assert "ANTHROPIC_API_KEY" in r.json()["detail"]


def test_scan_proposes_changes_for_receipt(client, fake_extractor):
    rice = item(client, name="米", unit="kg", quantity=1, min_quantity=2)
    fake_extractor.result = Extraction(
        items=[
            ExtractedItem(name="香米", quantity=5, unit="kg", matched_item_id=rice["id"], source_text="香米 5KG"),
            ExtractedItem(name="牛奶", quantity=2, unit="盒", matched_item_id=None, source_text="鮮奶 x2"),
            # Claude guessed an id we never offered: must be ignored
            ExtractedItem(name="麵包", quantity=1, unit="個", matched_item_id=999, source_text="麵包"),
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

    # the extractor was told what we already have
    assert fake_extractor.calls[0]["existing"][0]["name"] == "米"
    # nothing is applied until the user confirms
    assert client.get(f"/items/{rice['id']}").json()["quantity"] == 1


def test_scan_matches_by_name_when_claude_gives_no_id(client, fake_extractor):
    tp = item(client, name="廁紙", unit="卷", quantity=3)
    fake_extractor.result = Extraction(
        items=[ExtractedItem(name="廁紙", quantity=10, unit="卷", matched_item_id=None, source_text="廁紙10卷")]
    )
    p = scan(client).json()["proposals"][0]
    assert p["item_id"] == tp["id"] and p["resulting_quantity"] == 13


def test_shelf_scan_sets_counts(client, fake_extractor):
    eggs = item(client, name="雞蛋", unit="隻", quantity=10)
    fake_extractor.result = Extraction(
        items=[ExtractedItem(name="雞蛋", quantity=4, unit="隻", matched_item_id=eggs["id"], source_text="4 eggs")]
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


# ---- extract_items itself, with a fake Anthropic client ----


class FakeClient:
    """Mimics client.beta.messages.parse just enough for extract_items."""

    def __init__(self, parsed, stop_reason="end_turn"):
        self.kwargs = None
        self._response = SimpleNamespace(parsed_output=parsed, stop_reason=stop_reason)
        self.beta = SimpleNamespace(messages=SimpleNamespace(parse=self._parse))

    def _parse(self, **kwargs):
        self.kwargs = kwargs
        return self._response


def test_extract_items_builds_request_and_cleans_ids():
    parsed = Extraction(
        items=[
            ExtractedItem(name="米", quantity=5, unit="kg", matched_item_id=1, source_text="米"),
            ExtractedItem(name="鹽", quantity=1, unit="包", matched_item_id=42, source_text="鹽"),
        ]
    )
    fake = FakeClient(parsed)
    out = extract.extract_items(
        PNG, "image/png", [{"id": 1, "name": "米", "unit": "kg"}], kind="receipt", client=fake
    )
    assert [i.matched_item_id for i in out.items] == [1, None]

    kw = fake.kwargs
    assert kw["model"] == extract.DEFAULT_MODEL
    assert kw["output_format"] is Extraction
    assert kw["output_config"] == {"effort": extract.DEFAULT_EFFORT}
    image_block, text_block = kw["messages"][0]["content"]
    assert image_block["type"] == "image" and image_block["source"]["media_type"] == "image/png"
    assert '"name": "米"' in text_block["text"]


@pytest.mark.parametrize("stop_reason", ["refusal", "max_tokens"])
def test_extract_items_raises_on_bad_stop(stop_reason):
    with pytest.raises(extract.ExtractionError):
        extract.extract_items(PNG, "image/png", [], client=FakeClient(None, stop_reason))


def test_extract_items_rejects_unknown_prompt():
    with pytest.raises(ValueError):
        extract.extract_items(PNG, "image/png", [], prompt_version="nope", client=FakeClient(None))
