"""Test harness: no network, mocked Aristotle, throwaway data dir."""

from __future__ import annotations

import socket

import pytest
from fastapi.testclient import TestClient

from aristotle_api.config import DEFAULT_DYNAMIC_ENVIRONMENT_ID, Settings
from aristotle_api.gateway import MockGateway
from aristotle_api.main import create_app

_real_connect = socket.socket.connect


def _guarded_connect(self, address):
    host = address[0] if isinstance(address, tuple) else address
    if isinstance(host, str) and host not in ("127.0.0.1", "localhost", "::1") and not host.startswith("/"):
        raise RuntimeError(f"tests must not reach the network (tried {address!r})")
    return _real_connect(self, address)


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    monkeypatch.setattr(socket.socket, "connect", _guarded_connect)
    monkeypatch.delenv("ARISTOTLE_API_KEY", raising=False)



# Local RSA JWKS so tests never fetch Dynamic over the network.
_AUTH_KEY = None
_AUTH_JWKS = None
TEST_DYNAMIC_SUB = "test-user-1"


def _auth_pair():
    global _AUTH_KEY, _AUTH_JWKS
    if _AUTH_KEY is None:
        import jwt
        from cryptography.hazmat.primitives.asymmetric import rsa
        from jwt.utils import to_base64url_uint

        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        pub = key.public_key().public_numbers()
        _AUTH_KEY = key
        _AUTH_JWKS = {"keys": [{
            "kty": "RSA", "kid": "test-1", "alg": "RS256", "use": "sig",
            "n": to_base64url_uint(pub.n).decode(),
            "e": to_base64url_uint(pub.e).decode(),
        }]}
        # jwt imported so the encoder is available in sign_test_token
        del jwt
    return _AUTH_KEY, _AUTH_JWKS


def sign_test_token(**claims) -> str:
    import time
    import jwt as pyjwt

    key, _ = _auth_pair()
    now = int(time.time())
    env = DEFAULT_DYNAMIC_ENVIRONMENT_ID
    payload = {
        "iss": f"app.dynamicauth.com/{env}",
        "aud": env,
        "sub": TEST_DYNAMIC_SUB,
        "iat": now,
        "exp": now + 3600,
        "scope": "user:basic",
        **claims,
    }
    return pyjwt.encode(payload, key, algorithm="RS256", headers={"kid": "test-1"})


class Clock:
    def __init__(self) -> None:
        self.t = 1000.0

    def __call__(self) -> float:
        return self.t

    def advance(self, s: float) -> None:
        self.t += s


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def gw(clock):
    return MockGateway(clock=clock, run_seconds=30, credits_per_second=2.0, starting_credits=500)


@pytest.fixture
def settings(tmp_path):
    _, jwks = _auth_pair()
    env = DEFAULT_DYNAMIC_ENVIRONMENT_ID
    return Settings(
        mode="mock",
        data_dir=tmp_path / "data",
        cap_poll_seconds=3600,
        default_cap_credits=300,
        dynamic_environment_id=env,
        dynamic_issuer=f"app.dynamicauth.com/{env}",
        dynamic_audience=env,
        dynamic_jwks=jwks,
    )


@pytest.fixture
def auth_token():
    return sign_test_token()


@pytest.fixture
def client(settings, gw, auth_token):
    app = create_app(settings, gw)
    with TestClient(app) as c:
        c.headers["Authorization"] = f"Bearer {auth_token}"
        c.gw = gw
        c.app_ = app
        c.auth_token = auth_token
        yield c


@pytest.fixture
def raw_client(settings, gw):
    """TestClient with no Authorization header."""
    app = create_app(settings, gw)
    with TestClient(app) as c:
        c.gw = gw
        c.app_ = app
        yield c


def make_vault(client, **kw) -> dict:
    body = {"run_cargo": False, **kw}
    r = client.post("/api/codegen", json=body)
    assert r.status_code == 200, r.text
    b = r.json()
    # Son of Anton spec-approval gate: codegen bundles carry a SPEC.md, and
    # submit prepare is blocked until it is approved. The standard fixture
    # approves it; gate tests build/approve explicitly or edit the spec after.
    if b.get("spec"):
        ra = client.post(f"/api/bundles/{b['id']}/spec/approve")
        assert ra.status_code == 200, ra.text
        b = client.get(f"/api/bundles/{b['id']}").json()
    return b


def submit_payload(bundle_id: str, **kw) -> dict:
    return {"bundle_id": bundle_id, "name": "clawd/test", "scope": "supplied_code_only", "cap_credits": 10.0,
            "cancel_at_cap": True, "questions": True, **kw}
