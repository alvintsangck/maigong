import pytest
from fastapi.testclient import TestClient
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel, create_engine

from app import db, models  # noqa: F401
from app.db import get_session
from app.main import app

PASSWORD = "test-only-password"


@pytest.fixture
def anon(monkeypatch):
    """Not logged in."""
    monkeypatch.setenv("MAIGONG_PASSWORD", PASSWORD)
    monkeypatch.setenv("MAIGONG_SECRET", "test-only-secret-" + "x" * 32)
    monkeypatch.delenv("MAIGONG_COOKIE_SECURE", raising=False)
    monkeypatch.delenv("MAIGONG_SESSION_DAYS", raising=False)
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    SQLModel.metadata.create_all(engine)
    monkeypatch.setattr(db, "engine", engine)

    def override_session():
        with Session(engine) as session:
            yield session

    app.dependency_overrides[get_session] = override_session
    # The login cookie is Secure, so it needs https.
    with TestClient(app, base_url="https://testserver") as c:
        yield c
    app.dependency_overrides.clear()


@pytest.fixture
def client(anon):
    r = anon.post("/auth/login", json={"password": PASSWORD})
    assert r.status_code == 204, r.text
    return anon
