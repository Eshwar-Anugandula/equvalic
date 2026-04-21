"""
Auth Router - Login/Logout using login_creds.json (no signup).
Session-based; session ID passed via X-Session-ID header to all endpoints.
"""
import json
import time
import uuid
from pathlib import Path
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

router = APIRouter(prefix="/auth", tags=["auth"])

# In-memory session store: session_id -> { "username", "created_at" }
sessions: dict[str, dict] = {}

# Path to login credentials (hardcoded credentials in JSON)
BASE_DIR = Path(__file__).parent.parent.parent
LOGIN_CREDS_PATH = BASE_DIR / "login_creds" / "login_creds.json"

# Session TTL (seconds) — prevents unbounded memory growth (optimization #11)
SESSION_TTL_SECONDS = 7 * 24 * 3600

# Cached credentials file (rarely changes at runtime)
_creds_cache: dict | None = None


class LoginRequest(BaseModel):
    username: str
    password: str


class LoginResponse(BaseModel):
    session_id: str
    username: str
    message: str = "Login successful"


def _load_creds() -> dict:
    """Load username/password from login_creds.json (cached)."""
    global _creds_cache
    if _creds_cache is not None:
        return _creds_cache
    if not LOGIN_CREDS_PATH.exists():
        raise HTTPException(status_code=500, detail="Login credentials file not found")
    try:
        with open(LOGIN_CREDS_PATH, "r", encoding="utf-8") as f:
            _creds_cache = json.load(f)
        return _creds_cache
    except (json.JSONDecodeError, IOError) as e:
        raise HTTPException(status_code=500, detail=f"Invalid login credentials file: {e}")


def invalidate_creds_cache() -> None:
    """Call if login_creds.json is replaced at runtime (tests / admin)."""
    global _creds_cache
    _creds_cache = None


def is_valid_session(session_id: str | None) -> bool:
    """Check if session_id exists and is not expired."""
    if not session_id or not session_id.strip():
        return False
    sid = session_id.strip()
    rec = sessions.get(sid)
    if not rec:
        return False
    created = rec.get("created_at", 0)
    if time.time() - created > SESSION_TTL_SECONDS:
        try:
            del sessions[sid]
        except KeyError:
            pass
        return False
    return True


def get_session_username(session_id: str | None) -> str | None:
    """Return username for valid session, else None."""
    if not session_id or not session_id.strip():
        return None
    sid = session_id.strip()
    rec = sessions.get(sid)
    if not rec:
        return None
    if time.time() - rec.get("created_at", 0) > SESSION_TTL_SECONDS:
        try:
            del sessions[sid]
        except KeyError:
            pass
        return None
    return rec.get("username")


@router.post("/login", response_model=LoginResponse)
async def login(body: LoginRequest):
    """Authenticate using credentials from login_creds/login_creds.json. No signup."""
    creds = _load_creds()
    expected_user = creds.get("username", "").strip()
    expected_pass = creds.get("password", "").strip()
    if body.username.strip() != expected_user or body.password.strip() != expected_pass:
        raise HTTPException(status_code=401, detail="Invalid username or password")
    session_id = str(uuid.uuid4())
    sessions[session_id] = {"username": body.username.strip(), "created_at": time.time()}
    return LoginResponse(session_id=session_id, username=body.username.strip())


@router.post("/logout")
async def logout(request: Request):
    """End session. Requires X-Session-ID header."""
    session_id = request.headers.get("X-Session-ID", "").strip()
    if session_id and session_id in sessions:
        del sessions[session_id]
    return {"message": "Logged out"}


@router.get("/me")
async def me(request: Request):
    """Return current user info if session is valid. Requires X-Session-ID header."""
    session_id = request.headers.get("X-Session-ID", "").strip()
    if not is_valid_session(session_id):
        raise HTTPException(status_code=401, detail="Not logged in")
    username = get_session_username(session_id)
    return {"username": username, "logged_in": True}
