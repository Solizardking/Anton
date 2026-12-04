"""Test harness: no network, mocked Aristotle, throwaway data dir."""

from __future__ import annotations

import socket

import pytest
from fastapi.testclient import TestClient

from aristotle_api.config import Settings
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
    return Settings(mode="mock", data_dir=tmp_path / "data", cap_poll_seconds=3600, default_cap_credits=300)


@pytest.fixture
def client(settings, gw):
    app = create_app(settings, gw)
    with TestClient(app) as c:
        c.gw = gw
        c.app_ = app
        yield c


def make_vault(client, **kw) -> dict:
    body = {"run_cargo": False, **kw}
    r = client.post("/api/codegen", json=body)
    assert r.status_code == 200, r.text
    return r.json()


def submit_payload(bundle_id: str, **kw) -> dict:
    return {"bundle_id": bundle_id, "name": "clawd/test", "scope": "supplied_code_only", "cap_credits": 10.0,
            "cancel_at_cap": True, "questions": True, **kw}
