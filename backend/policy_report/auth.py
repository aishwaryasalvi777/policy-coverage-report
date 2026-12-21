"""Temporary single-user login for the hosted demo (no AI here: plain code).

One shared username and password, set as host secrets (APP_USER, APP_PASSWORD). The login is
off when they are not set, so a local `make serve` behaves exactly as before.

The session is a signed cookie: "<expiry>.<HMAC-SHA256(expiry)>". The signing secret is
SESSION_SECRET if set, else derived from the credentials, so changing the password logs
everyone out. Standard library only (hmac, hashlib, secrets): no new dependency.

This is a stopgap for sharing a demo with a small team, not real accounts: no per-person
identity, no password reset, no audit trail.
"""

from __future__ import annotations

import hashlib
import hmac
import os
import time

from . import config

COOKIE = "pr_session"
SESSION_S = 12 * 3600

# API paths reachable without logging in: the login itself, and the health check the host uses.
PUBLIC_PATHS = {"/api/login", "/api/logout", "/api/session", "/api/status"}


def _secret() -> bytes:
    raw = os.environ.get("SESSION_SECRET", "")
    if not raw:
        creds = config.auth_credentials() or ("", "")
        raw = f"policy-report|{creds[0]}|{creds[1]}"
    return hashlib.sha256(raw.encode()).digest()


def _sign(expiry: int) -> str:
    return hmac.new(_secret(), str(expiry).encode(), hashlib.sha256).hexdigest()


def check_password(username: str, password: str) -> bool:
    creds = config.auth_credentials()
    if creds is None:
        return False
    # compare both, always, in constant time: no early exit that leaks which one was wrong
    ok_user = hmac.compare_digest(username.encode(), creds[0].encode())
    ok_pw = hmac.compare_digest(password.encode(), creds[1].encode())
    return ok_user and ok_pw


def new_token(now: float | None = None) -> str:
    expiry = int((now or time.time()) + SESSION_S)
    return f"{expiry}.{_sign(expiry)}"


def valid(token: str | None, now: float | None = None) -> bool:
    if not config.auth_enabled():
        return True
    if not token or "." not in token:
        return False
    exp, sig = token.split(".", 1)
    if not exp.isdigit() or int(exp) < (now or time.time()):
        return False
    return hmac.compare_digest(sig, _sign(int(exp)))


def needs_login(path: str) -> bool:
    return config.auth_enabled() and path.startswith("/api/") and path not in PUBLIC_PATHS
