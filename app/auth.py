import hashlib
import hmac
import os
import secrets
import threading
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import APIRouter, HTTPException, Request, Response, status
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse
from sqlmodel import Session, SQLModel, col, delete

from app import db
from app.models import LoginSession

MIN_PASSWORD_LENGTH = 12
MIN_SECRET_LENGTH = 32

STATIC_DIR = Path(__file__).parent / "static"
# Anything not listed needs a login, so new routes are protected by default.
PUBLIC_READS = {"/", "/health"} | {
    "/" + p.relative_to(STATIC_DIR).as_posix() for p in STATIC_DIR.rglob("*") if p.is_file()
}
PUBLIC_WRITES = {"/auth/login", "/auth/logout"}
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


class ConfigError(RuntimeError):
    pass


@dataclass(frozen=True)
class AuthSettings:
    password: str = field(repr=False)
    secret: str = field(repr=False)
    cookie_secure: bool = True
    session_days: int = 30

    @classmethod
    def from_env(cls, env: Mapping[str, str] = os.environ) -> AuthSettings:
        password = env.get("MAIGONG_PASSWORD", "")
        secret = env.get("MAIGONG_SECRET", "")
        if len(password) < MIN_PASSWORD_LENGTH:
            raise ConfigError(
                f"請設定 MAIGONG_PASSWORD（最少 {MIN_PASSWORD_LENGTH} 個字），睇 README「Login」"
            )
        if len(secret) < MIN_SECRET_LENGTH:
            raise ConfigError(
                f"請設定 MAIGONG_SECRET（最少 {MIN_SECRET_LENGTH} 個字），睇 README「Login」"
            )
        secure = env.get("MAIGONG_COOKIE_SECURE", "true").strip().lower()
        if secure not in ("true", "false"):
            raise ConfigError("MAIGONG_COOKIE_SECURE 只可以係 true 或者 false")
        days = env.get("MAIGONG_SESSION_DAYS", "30").strip()
        if not days.isdecimal() or not 1 <= int(days) <= 365:
            raise ConfigError("MAIGONG_SESSION_DAYS 要係 1 至 365")
        return cls(password, secret, secure == "true", int(days))

    @property
    def cookie_name(self) -> str:
        # Browsers reject __Host- cookies that are not Secure.
        return "__Host-maigong_session" if self.cookie_secure else "maigong_session"

    @property
    def max_age(self) -> int:
        return self.session_days * 24 * 60 * 60


def _bytes(text: str) -> bytes:
    return text.encode("utf-8", "surrogatepass")


class LoginLimiter:
    # The overall limit is needed because X-Forwarded-For can be faked to look like many clients.

    def __init__(
        self,
        per_client: int = 5,
        overall: int = 30,
        window: int = 15 * 60,
        clock: Callable[[], float] = time.monotonic,
    ):
        self.per_client, self.overall, self.window, self.clock = per_client, overall, window, clock
        self._failures: list[tuple[float, str]] = []
        self._lock = threading.Lock()

    def attempt(self, client: str, check: Callable[[], bool]) -> tuple[bool, int]:
        """Returns (ok, seconds to wait if blocked)."""
        with self._lock:
            now = self.clock()
            self._failures = [f for f in self._failures if now - f[0] < self.window]
            mine = [t for t, c in self._failures if c == client]
            waits = []
            if len(mine) >= self.per_client:
                waits.append(mine[0] + self.window - now)
            if len(self._failures) >= self.overall:
                waits.append(self._failures[0][0] + self.window - now)
            if waits:
                return False, int(max(waits)) + 1
            if check():
                self._failures = [f for f in self._failures if f[1] != client]
                return True, 0
            self._failures.append((now, client))
            return False, 0


class Auth:
    def __init__(self, settings: AuthSettings, limiter: LoginLimiter | None = None):
        self.settings = settings
        self.limiter = limiter or LoginLimiter()
        # Keyed on both, so changing the password or the secret ends every session.
        self._key = hmac.digest(_bytes(settings.secret), _bytes(settings.password), "sha256")

    def check_password(self, attempt: str) -> bool:
        return hmac.compare_digest(_bytes(attempt), _bytes(self.settings.password))

    def _hash(self, token: str) -> str:
        return hmac.new(self._key, _bytes(token), hashlib.sha256).hexdigest()

    def start_session(self) -> str:
        token = secrets.token_urlsafe(32)
        now = int(time.time())
        with Session(db.engine) as session:
            session.exec(delete(LoginSession).where(col(LoginSession.expires_at) <= now))
            session.add(
                LoginSession(token_hash=self._hash(token), expires_at=now + self.settings.max_age)
            )
            session.commit()
        return token

    def is_valid(self, token: str) -> bool:
        with Session(db.engine) as session:
            row = session.get(LoginSession, self._hash(token))
            return row is not None and row.expires_at > time.time()

    def end_session(self, token: str) -> None:
        with Session(db.engine) as session:
            row = session.get(LoginSession, self._hash(token))
            if row is not None:
                session.delete(row)
                session.commit()


def is_cross_site(request: Request) -> bool:
    # Browsers may omit Sec-Fetch-Site on plain http, so fall back to Origin.
    fetch_site = request.headers.get("sec-fetch-site")
    if fetch_site is not None:
        return fetch_site not in ("same-origin", "none")
    origin = request.headers.get("origin")
    if origin is not None:
        return urlsplit(origin).netloc != request.headers.get("host", "")
    return False


async def require_login(request: Request, call_next) -> Response:
    # Middleware rather than a dependency: FastAPI reads the upload before running dependencies.
    path = request.url.path
    safe = request.method in SAFE_METHODS
    if not safe and is_cross_site(request):
        return JSONResponse({"detail": "唔接受其他網站嘅請求"}, status_code=403)

    if safe and path in PUBLIC_READS:
        return await call_next(request)

    if path not in PUBLIC_WRITES:
        auth: Auth = request.app.state.auth
        token = request.cookies.get(auth.settings.cookie_name)
        if not token or not await run_in_threadpool(auth.is_valid, token):
            return JSONResponse(
                {"detail": "請先登入"}, status_code=401, headers={"Cache-Control": "no-store"}
            )
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    return response


class LoginRequest(SQLModel):
    password: str


router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/login", status_code=status.HTTP_204_NO_CONTENT)
def login(data: LoginRequest, request: Request, response: Response) -> None:
    auth: Auth = request.app.state.auth
    client = request.client.host if request.client else "unknown"
    ok, wait = auth.limiter.attempt(client, lambda: auth.check_password(data.password))
    if wait:
        raise HTTPException(
            status_code=429,
            detail=f"試錯太多次，請等 {-(-wait // 60)} 分鐘再試",
            headers={"Retry-After": str(wait)},
        )
    if not ok:
        raise HTTPException(status_code=401, detail="密碼唔啱")
    response.set_cookie(
        auth.settings.cookie_name,
        auth.start_session(),
        max_age=auth.settings.max_age,
        path="/",
        secure=auth.settings.cookie_secure,
        httponly=True,
        samesite="strict",
    )


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(request: Request, response: Response) -> None:
    auth: Auth = request.app.state.auth
    token = request.cookies.get(auth.settings.cookie_name)
    if token:
        auth.end_session(token)
    response.delete_cookie(
        auth.settings.cookie_name,
        path="/",
        secure=auth.settings.cookie_secure,
        httponly=True,
        samesite="strict",
    )
