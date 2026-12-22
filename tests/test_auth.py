"""Login protection. `anon` is a stranger, `client` has logged in."""

import logging
import re

import pytest
from sqlmodel import Session, select

from app import auth, db
from app.auth import Auth, AuthSettings, ConfigError, LoginLimiter
from app.main import app
from app.models import LoginSession
from tests.conftest import PASSWORD

COOKIE = "__Host-maigong_session"
SECRET = "s" * 32


def login(client, password=PASSWORD, **kw):
    return client.post("/auth/login", json={"password": password}, **kw)


def api_routes():
    # The schema lists every route, including ones added later or from a router
    for path, methods in app.openapi()["paths"].items():
        for method in methods:
            if path != "/health" and not path.startswith("/auth/"):
                yield method.upper(), re.sub(r"{\w+}", "1", path)


# ---- who gets in ----


def test_every_api_route_needs_login(anon):
    routes = list(api_routes())
    assert ("POST", "/receipts/scan") in routes and ("DELETE", "/items/1") in routes
    assert len(routes) >= 10
    for method, path in [*routes, ("GET", "/docs"), ("GET", "/openapi.json"), ("GET", "/nope")]:
        r = anon.request(method, path)
        assert r.status_code == 401, (method, path)
        assert r.json() == {"detail": "請先登入"}
        assert r.headers["cache-control"] == "no-store"


def test_stranger_write_changes_nothing(client):
    token = client.cookies[COOKIE]
    client.cookies.clear()
    assert client.post("/items", json={"name": "米"}).status_code == 401
    client.cookies.set(COOKIE, token)
    assert client.get("/items").json() == []


def test_health_and_app_shell_are_public(anon):
    for path in ("/health", "/", "/app.js", "/sw.js", "/style.css", "/icons/icon-192.png"):
        assert anon.get(path).status_code == 200, path


def test_login_then_use(client):
    assert client.post("/items", json={"name": "米"}).status_code == 201
    r = client.get("/items")
    assert [i["name"] for i in r.json()] == ["米"]
    assert r.headers["cache-control"] == "no-store"
    assert client.get("/docs").status_code == 200


def test_wrong_password_and_made_up_cookie(anon):
    r = login(anon, "wrong")
    assert r.status_code == 401 and "set-cookie" not in r.headers
    anon.cookies.set(COOKIE, "made-up")
    assert anon.get("/items").status_code == 401


# ---- sessions ----


def test_logout_kills_the_session_even_for_a_copied_cookie(client):
    token = client.cookies[COOKIE]
    r = client.post("/auth/logout")
    assert r.status_code == 204
    assert COOKIE not in client.cookies
    assert client.get("/items").status_code == 401

    client.cookies.set(COOKIE, token)
    assert client.get("/items").status_code == 401


def test_logout_leaves_other_phones_logged_in(client):
    first = client.cookies[COOKIE]
    client.cookies.clear()
    login(client)
    client.post("/auth/logout")
    client.cookies.set(COOKIE, first)
    assert client.get("/items").status_code == 200


def test_session_expires(client, monkeypatch):
    later = auth.time.time() + 30 * 24 * 60 * 60 + 1
    monkeypatch.setattr(auth.time, "time", lambda: later)
    assert client.get("/items").status_code == 401


def test_changing_password_or_secret_ends_sessions(client):
    token = client.cookies[COOKIE]
    old = app.state.auth.settings
    assert Auth(old).is_valid(token)
    assert not Auth(AuthSettings("another-password", old.secret)).is_valid(token)
    assert not Auth(AuthSettings(old.password, SECRET)).is_valid(token)


def test_database_does_not_hold_the_token(client):
    with Session(db.engine) as session:
        (row,) = session.exec(select(LoginSession)).all()
    assert client.cookies[COOKIE] not in row.token_hash


def test_cookie_attributes(anon):
    cookie = login(anon).headers["set-cookie"]
    assert cookie.startswith(COOKIE + "=")
    parts = {p.strip().lower() for p in cookie.split(";")[1:]}
    assert {"httponly", "secure", "samesite=strict", "path=/", "max-age=2592000"} <= parts
    assert not any(p.startswith("domain") for p in parts)


# ---- CSRF ----


@pytest.mark.parametrize("headers", [
    {"Sec-Fetch-Site": "cross-site"},
    {"Sec-Fetch-Site": "same-site"},
    {"Origin": "https://evil.example"},
    {"Origin": "null"},
])
def test_writes_from_other_sites_are_refused(client, headers):
    assert client.post("/items", json={"name": "米"}, headers=headers).status_code == 403
    assert client.post("/auth/logout", headers=headers).status_code == 403
    assert login(client, headers=headers).status_code == 403
    assert client.get("/items").json() == []  # still logged in, nothing added


@pytest.mark.parametrize("headers", [
    {"Sec-Fetch-Site": "same-origin", "Origin": "https://testserver"},
    {"Origin": "https://testserver"},
])
def test_writes_from_our_own_page_work(client, headers):
    assert client.post("/items", json={"name": "米"}, headers=headers).status_code == 201


# ---- password guessing ----


def test_guessing_is_blocked_even_with_the_right_password(anon):
    for _ in range(5):
        assert login(anon, "wrong").status_code == 401
    r = login(anon)
    assert r.status_code == 429
    assert 0 < int(r.headers["retry-after"]) <= 15 * 60 + 1
    assert "分鐘" in r.json()["detail"]


def test_limiter_window_and_overall_cap():
    now = [0.0]
    limiter = LoginLimiter(per_client=2, overall=3, window=60, clock=lambda: now[0])
    wrong, right = (lambda: False), (lambda: True)

    limiter.attempt("a", wrong)
    assert limiter.attempt("a", right) == (True, 0)  # success clears a's count
    limiter.attempt("a", wrong)
    limiter.attempt("a", wrong)
    assert limiter.attempt("a", right)[0] is False
    assert limiter.attempt("b", right) == (True, 0)  # others are not affected yet

    limiter.attempt("b", wrong)  # third failure overall
    ok, wait = limiter.attempt("c", right)
    assert not ok and wait > 0

    now[0] = 60
    assert limiter.attempt("a", right) == (True, 0)


# ---- settings ----


@pytest.mark.parametrize("env", [
    {},
    {"MAIGONG_PASSWORD": PASSWORD},
    {"MAIGONG_PASSWORD": "short", "MAIGONG_SECRET": SECRET},
    {"MAIGONG_PASSWORD": PASSWORD, "MAIGONG_SECRET": "weak-secret"},
    {"MAIGONG_PASSWORD": PASSWORD, "MAIGONG_SECRET": SECRET, "MAIGONG_COOKIE_SECURE": "maybe"},
    {"MAIGONG_PASSWORD": PASSWORD, "MAIGONG_SECRET": SECRET, "MAIGONG_SESSION_DAYS": "0"},
])
def test_refuses_bad_settings_without_showing_them(env):
    with pytest.raises(ConfigError) as e:
        AuthSettings.from_env(env)
    for name in ("MAIGONG_PASSWORD", "MAIGONG_SECRET"):
        if env.get(name):
            assert env[name] not in str(e.value)


def test_plain_http_cookie_is_opt_in():
    s = AuthSettings.from_env({"MAIGONG_PASSWORD": PASSWORD, "MAIGONG_SECRET": SECRET,
                               "MAIGONG_COOKIE_SECURE": "false"})
    assert not s.cookie_secure and s.cookie_name == "maigong_session"
    assert PASSWORD not in repr(s) and SECRET not in repr(s)


def test_password_is_not_logged(anon, caplog):
    caplog.set_level(logging.DEBUG)
    login(anon, "a-wrong-guess")
    login(anon)
    assert "a-wrong-guess" not in caplog.text and PASSWORD not in caplog.text


def test_service_worker_only_caches_public_files(anon):
    shell = re.search(r"const SHELL = \[(.*?)\]", anon.get("/sw.js").text, re.S).group(1)
    paths = re.findall(r'"([^"]+)"', shell)
    assert "/" in paths and set(paths) <= auth.PUBLIC_READS - {"/health"}
