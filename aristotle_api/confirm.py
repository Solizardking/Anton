"""One-time confirmation tokens for billed actions (submit, continue).

prepare() hashes the canonical request payload (including the bundle's content hash) and returns a random
token bound to that hash. consume() burns the token on first use, success or not, and succeeds only if the
payload hashes identically. Tokens expire after a TTL. Nothing ever consumes a token except the matching
HTTP endpoint, so runs cannot chain themselves.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import secrets
import threading
import time


def canonical(payload: dict) -> str:
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def digest(payload: dict) -> str:
    return hashlib.sha256(canonical(payload).encode()).hexdigest()


class ConfirmationError(Exception):
    def __init__(self, message: str, status_code: int = 409):
        super().__init__(message)
        self.status_code = status_code


class ConfirmationStore:
    def __init__(self, ttl_seconds: int = 600, clock=time.monotonic) -> None:
        self.ttl = ttl_seconds
        self.clock = clock
        self._tokens: dict[str, tuple[str, float, str]] = {}
        self._lock = threading.Lock()

    def issue(self, action: str, payload: dict) -> tuple[str, float]:
        token = secrets.token_urlsafe(32)
        with self._lock:
            now = self.clock()
            self._tokens = {k: v for k, v in self._tokens.items() if v[1] > now}
            self._tokens[token] = (digest({"action": action, **payload}), now + self.ttl, action)
        return token, self.ttl

    def consume(self, token: str, action: str, payload: dict) -> None:
        if not token:
            raise ConfirmationError("confirmation_token is required; call the prepare endpoint and confirm in the UI", 428)
        with self._lock:
            entry = self._tokens.pop(token, None)  # burned on any attempt
        if entry is None:
            raise ConfirmationError("confirmation token is unknown or already used")
        h, expires, tok_action = entry
        if self.clock() > expires:
            raise ConfirmationError("confirmation token expired; prepare and confirm again")
        if tok_action != action:
            raise ConfirmationError("confirmation token was issued for a different action")
        if not hmac.compare_digest(h, digest({"action": action, **payload})):
            raise ConfirmationError("request does not match what was confirmed; prepare and confirm again")
