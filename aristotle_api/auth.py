"""Verify Dynamic JWTs (RS256 via environment JWKS) and the Ergo service secret.

JWKS URL (from https://www.dynamic.xyz/docs/auth/tokens):
  GET https://app.dynamicauth.com/api/v0/sdk/{environmentId}/.well-known/jwks
Issuer is `app.dynamicauth.com/{environmentId}`. Audience defaults to the
environment id. API Gateway's JWT authorizer is not used: Dynamic's issuer is
not an OIDC discovery URL and the JWKS path is not `{iss}/.well-known/jwks.json`.
"""

from __future__ import annotations

import hmac
import json
import threading
import time
import urllib.request
from dataclasses import dataclass
from typing import Any

import jwt
from jwt import PyJWK
from starlette.requests import Request

from aristotle_api.config import DEFAULT_DYNAMIC_ENVIRONMENT_ID, Settings

# Public, not secret. Documented in the Dynamic console and in this repo.
DEFAULT_JWKS_URL = (
    f"https://app.dynamicauth.com/api/v0/sdk/{DEFAULT_DYNAMIC_ENVIRONMENT_ID}/.well-known/jwks"
)
DEFAULT_ISSUER = f"app.dynamicauth.com/{DEFAULT_DYNAMIC_ENVIRONMENT_ID}"
DEFAULT_AUDIENCE = DEFAULT_DYNAMIC_ENVIRONMENT_ID

_jwks_lock = threading.Lock()
_jwks_cache: dict[str, tuple[float, dict[str, Any]]] = {}
_JWKS_TTL = 600.0
_JWKS_MIN_REFRESH = 30.0  # an unknown key id cannot make us refetch more often than this


class AuthError(Exception):
    def __init__(self, detail: str = "unauthorized") -> None:
        self.detail = detail
        super().__init__(detail)


@dataclass(frozen=True)
class Principal:
    kind: str  # "user" | "service"
    user_id: str


def is_public_path(path: str, method: str) -> bool:
    if method.upper() == "OPTIONS":
        return True
    if path in {"/api/health", "/health"}:
        return True
    if path.startswith("/api/"):
        return False
    return True


def authenticate(request: Request, settings: Settings) -> Principal:
    header = request.headers.get("authorization") or request.headers.get("Authorization") or ""
    scheme, _, cred = header.partition(" ")
    if scheme.lower() != "bearer" or not cred.strip():
        raise AuthError("missing bearer token")
    token = cred.strip()
    secret = (settings.service_secret or "").strip()
    if secret and _looks_like_service_token(token) and _const_eq(token, secret):
        return Principal(kind="service", user_id="service:ergo")
    return verify_dynamic_jwt(token, settings)


def _looks_like_service_token(token: str) -> bool:
    # Dynamic access tokens are JWTs (two dots). The service secret is not.
    return token.count(".") != 2


def _const_eq(a: str, b: str) -> bool:
    return hmac.compare_digest(a.encode(), b.encode())


def verify_dynamic_jwt(token: str, settings: Settings) -> Principal:
    try:
        header = jwt.get_unverified_header(token)
    except jwt.PyJWTError as e:
        raise AuthError("invalid token") from e
    if header.get("alg") != "RS256":
        raise AuthError("invalid token")
    kid = header.get("kid")
    key = _signing_key(settings, kid)
    issuer = settings.dynamic_issuer or DEFAULT_ISSUER
    audience = settings.dynamic_audience or DEFAULT_AUDIENCE
    try:
        claims = jwt.decode(
            token,
            key=key,
            algorithms=["RS256"],
            issuer=issuer,
            audience=audience,
            options={"require": ["exp", "iss", "aud", "sub"]},
        )
    except jwt.PyJWTError as e:
        raise AuthError("invalid token") from e
    scopes = str(claims.get("scope") or "").split()
    if "user:basic" not in scopes:
        raise AuthError("authentication incomplete")
    sub = str(claims.get("sub") or "").strip()
    if not sub:
        raise AuthError("invalid token")
    return Principal(kind="user", user_id=sub)


def _signing_key(settings: Settings, kid: str | None):
    jwks = _jwks(settings)
    keys = jwks.get("keys") or []
    if not keys:
        raise AuthError("invalid token")
    chosen = None
    if kid:
        for k in keys:
            if k.get("kid") == kid:
                chosen = k
                break
    elif len(keys) == 1:
        chosen = keys[0]
    if chosen is None:
        # Unknown kid: refresh once, then fail.
        jwks = _jwks(settings, force=True)
        for k in jwks.get("keys") or []:
            if k.get("kid") == kid:
                chosen = k
                break
    if chosen is None:
        raise AuthError("invalid token")
    try:
        return PyJWK.from_dict(chosen).key
    except Exception as e:
        raise AuthError("invalid token") from e


def _jwks(settings: Settings, force: bool = False) -> dict[str, Any]:
    if settings.dynamic_jwks:
        return settings.dynamic_jwks
    url = (settings.dynamic_jwks_url or DEFAULT_JWKS_URL).strip()
    if url.startswith("file:") or url.startswith("/") or url.startswith("{"):
        if url.startswith("{"):
            return json.loads(url)
        path = url[7:] if url.startswith("file://") else url[5:] if url.startswith("file:") else url
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    now = time.time()
    with _jwks_lock:
        hit = _jwks_cache.get(url)
        if hit and now - hit[0] < (_JWKS_MIN_REFRESH if force else _JWKS_TTL):
            return hit[1]
    req = urllib.request.Request(url, headers={"Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:  # noqa: S310 — allowlisted Dynamic JWKS host
            body = json.loads(resp.read().decode("utf-8"))
    except (OSError, ValueError) as e:
        if hit:
            return hit[1]  # keep signing people in through a short outage
        raise AuthError("sign-in keys are unavailable; try again shortly") from e
    with _jwks_lock:
        _jwks_cache[url] = (now, body)
    return body
