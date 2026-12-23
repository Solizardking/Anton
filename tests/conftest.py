"""Test harness: no network, a stand-in prover, a throwaway data dir."""

from __future__ import annotations

import socket

import pytest
from fastapi.testclient import TestClient

from anton_api.config import DEFAULT_DYNAMIC_ENVIRONMENT_ID, Settings
from anton_api.main import create_app
from fakes import FakeProver, wait

_real_connect = socket.socket.connect


def _guarded_connect(self, address):
    host = address[0] if isinstance(address, tuple) else address
    if isinstance(host, str) and host not in ("127.0.0.1", "localhost", "::1") and not host.startswith("/"):
        raise RuntimeError(f"tests must not reach the network (tried {address!r})")
    return _real_connect(self, address)


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    monkeypatch.setattr(socket.socket, "connect", _guarded_connect)
    for name in ("LEAN_PROVER_URL", "LEAN_PROVER_API_KEY", "LEAN_PROVER_LOCAL_URL", "GATEWAY_API_KEY", "OPENROUTER_API_KEY", "CLAWD_CLEF_MODEL"):
        monkeypatch.delenv(name, raising=False)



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


@pytest.fixture
def settings(tmp_path):
    _, jwks = _auth_pair()
    env = DEFAULT_DYNAMIC_ENVIRONMENT_ID
    return Settings(
        data_dir=tmp_path / "data",
        stream_interval_seconds=0.02,
        dynamic_environment_id=env,
        dynamic_issuer=f"app.dynamicauth.com/{env}",
        dynamic_audience=env,
        dynamic_jwks=jwks,
    )


@pytest.fixture
def auth_token():
    return sign_test_token()


@pytest.fixture
def prover():
    return FakeProver()


@pytest.fixture
def raw_client(settings, prover):
    """No Authorization header."""
    app = create_app(settings, prover)
    with TestClient(app) as c:
        c.app_ = app
        yield c


@pytest.fixture
def client(raw_client, auth_token):
    raw_client.headers["Authorization"] = f"Bearer {auth_token}"
    return raw_client


@pytest.fixture
def other():
    """Another signed-in person."""
    return {"Authorization": f"Bearer {sign_test_token(sub='someone-else')}"}


def make_vault(client, approve: bool = True, **kw) -> dict:
    r = client.post("/api/codegen", json={"run_cargo": False, **kw})
    assert r.status_code == 200, r.text
    if approve:
        r = client.post(f"/api/bundles/{r.json()['id']}/approve")
        assert r.status_code == 200, r.text
    return r.json()


def upload(client, files: dict[str, str], name: str = "proj", **kw) -> dict:
    r = client.post("/api/bundles/upload", files=[("files", (k, v.encode())) for k, v in files.items()], data={"name": name}, **kw)
    assert r.status_code == 200, r.text
    return r.json()


def start(client, bid: str, path: str = "runs", **body) -> dict:
    r = client.post(f"/api/bundles/{bid}/{path}", json=body or None)
    assert r.status_code == 202, r.text
    return r.json()


def finish(client, run: dict) -> dict:
    return wait(lambda: (lambda r: None if r["run"]["active"] else r)(client.get(f"/api/runs/{run['id']}").json()))
