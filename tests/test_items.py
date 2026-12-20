import pytest
from fastapi.testclient import TestClient
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel, create_engine

from app import models  # noqa: F401
from app.db import get_session
from app.main import app


@pytest.fixture
def client():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    SQLModel.metadata.create_all(engine)

    def override_session():
        with Session(engine) as session:
            yield session

    app.dependency_overrides[get_session] = override_session
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


def make(client, **kw):
    payload = {"name": "米", "category": "糧油", "unit": "kg", "quantity": 5, "min_quantity": 2}
    payload.update(kw)
    r = client.post("/items", json=payload)
    assert r.status_code == 201, r.text
    return r.json()


def test_create_and_list(client):
    rice = make(client)
    make(client, name="醬油", category="調味", unit="支", quantity=1, min_quantity=1)
    assert rice["is_low"] is False

    r = client.get("/items")
    assert r.status_code == 200
    assert [i["name"] for i in r.json()] == sorted(["米", "醬油"])

    r = client.get("/items", params={"category": "糧油"})
    assert [i["name"] for i in r.json()] == ["米"]


def test_duplicate_name_409(client):
    make(client)
    r = client.post("/items", json={"name": "米"})
    assert r.status_code == 409


def test_adjust_below_min_is_low(client):
    rice = make(client)
    r = client.post(f"/items/{rice['id']}/adjust", json={"delta": -4, "reason": "use"})
    assert r.status_code == 200
    body = r.json()
    assert body["quantity"] == 1
    assert body["is_low"] is True

    low = client.get("/low-stock").json()
    assert [i["name"] for i in low] == ["米"]
    assert [i["name"] for i in client.get("/items", params={"low_only": True}).json()] == ["米"]


def test_cannot_go_negative(client):
    rice = make(client)
    r = client.post(f"/items/{rice['id']}/adjust", json={"delta": -10, "reason": "use"})
    assert r.status_code == 400
    assert client.get(f"/items/{rice['id']}").json()["quantity"] == 5


def test_movements_newest_first(client):
    rice = make(client)
    client.post(f"/items/{rice['id']}/adjust", json={"delta": 3, "reason": "purchase"})
    r = client.get(f"/items/{rice['id']}/movements")
    assert r.status_code == 200
    moves = r.json()
    assert [m["reason"] for m in moves] == ["purchase", "initial"]
    assert [m["delta"] for m in moves] == [3, 5]


def test_update_then_delete(client):
    rice = make(client)
    r = client.patch(f"/items/{rice['id']}", json={"min_quantity": 10})
    assert r.status_code == 200
    body = r.json()
    assert body["min_quantity"] == 10
    assert body["is_low"] is True
    assert body["name"] == "米"

    r = client.delete(f"/items/{rice['id']}")
    assert r.status_code == 204
    assert client.get(f"/items/{rice['id']}").status_code == 404
    assert client.get("/items").json() == []


def test_frontend_is_served(client):
    r = client.get("/")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/html")
    assert "米缸" in r.text
    assert 'rel="manifest"' in r.text

    m = client.get("/manifest.webmanifest")
    assert m.status_code == 200
    assert m.json()["name"] == "米缸 MaiGong"

    for path in ("/sw.js", "/app.js", "/style.css", "/icons/icon-192.png", "/icons/icon-512.png"):
        assert client.get(path).status_code == 200, path

    # API routes still win over the static mount
    assert client.get("/health").json() == {"status": "ok"}
