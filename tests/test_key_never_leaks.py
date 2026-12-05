import logging
import sys
import types

from fastapi.testclient import TestClient

from conftest import make_vault, sign_test_token, submit_payload

SECRET = "arstl_TESTONLY_" + "Zq9" * 10


def _all_get_paths(client):
    pid = "mock-vault-complete"
    return ["/api/health", "/api/balance", "/api/projects", f"/api/projects/{pid}",
            f"/api/projects/{pid}/questions", f"/api/projects/{pid}/fix-prompt", "/api/runs/watchers",
            "/api/openapi.json", "/api/projects/mock-gate-partial", "/api/projects/mock-running-question"]


def test_key_absent_from_every_response_and_log(client, monkeypatch, caplog):
    monkeypatch.setenv("ARISTOTLE_API_KEY", SECRET)
    caplog.set_level(logging.DEBUG)
    bodies = []
    for path in _all_get_paths(client):
        r = client.get(path)
        bodies.append(r.text + str(dict(r.headers)))
    b = make_vault(client)
    bodies.append(str(b))
    prep = client.post("/api/runs/submit/prepare", json=submit_payload(b["id"])).json()
    bodies.append(str(prep))
    p = submit_payload(b["id"])
    bodies.append(client.post("/api/runs/submit", json={**p, "confirmation_token": prep["confirmation_token"]}).text)
    for text in bodies:
        assert SECRET not in text
    assert SECRET not in caplog.text


def test_health_reports_only_a_boolean(client, monkeypatch):
    monkeypatch.setenv("ARISTOTLE_API_KEY", SECRET)
    h = client.get("/api/health").json()
    assert isinstance(h["api_key_configured"], bool)
    assert SECRET not in str(h)


def test_no_route_accepts_or_returns_a_key(client):
    spec = client.get("/api/openapi.json").json()
    text = str(spec).lower()
    for word in ("api_key\"", "apikey", "set_key", "/login", "credentials"):
        assert word not in text
    for path in spec["paths"]:
        assert "key" not in path.lower() and "login" not in path.lower()


def test_upstream_error_text_is_redacted(monkeypatch, settings):
    """A live-gateway error that echoes the key is scrubbed before it reaches the browser."""
    monkeypatch.setenv("ARISTOTLE_API_KEY", SECRET)
    from aristotle_api.gateway import GatewayError, MockGateway
    from aristotle_api.main import create_app

    gw = MockGateway()

    async def bad():
        raise GatewayError(f"upstream said: bad key {SECRET} Authorization: Bearer {SECRET}", 401)

    gw.balance = bad
    with TestClient(create_app(settings, gw)) as c:
        c.headers["Authorization"] = f"Bearer {sign_test_token()}"
        r = c.get("/api/balance")
    assert r.status_code == 401 and SECRET not in r.text and "[REDACTED]" in r.text


def test_live_gateway_key_check_never_reads_key(monkeypatch):
    """LiveGateway.key_configured asks only where the key would come from."""
    calls = []
    fake_api = types.ModuleType("aristotlelib.api_request")
    fake_api.api_key_source = lambda: calls.append("source") or "environment"

    def get_api_key():  # pragma: no cover - must never be called
        raise AssertionError("key read")

    fake_api.get_api_key = get_api_key
    fake = types.ModuleType("aristotlelib")
    monkeypatch.setitem(sys.modules, "aristotlelib", fake)
    monkeypatch.setitem(sys.modules, "aristotlelib.api_request", fake_api)
    from aristotle_api.gateway import LiveGateway

    assert LiveGateway().key_configured() is True and calls == ["source"]
