"""Dynamic JWT and service-secret gates. Uses a local JWKS fixture; no network."""

from conftest import sign_test_token


def test_health_is_public(raw_client):
    r = raw_client.get("/api/health")
    assert r.status_code == 200, r.text
    assert r.json()["ok"] is True


def test_protected_route_401_without_token(raw_client):
    r = raw_client.get("/api/runs")
    assert r.status_code == 401
    assert "token" in r.json()["detail"].lower()


def test_protected_route_401_with_bad_token(raw_client):
    r = raw_client.get("/api/runs", headers={"Authorization": "Bearer not-a-jwt"})
    assert r.status_code == 401


def test_protected_route_401_tampered_token(raw_client, auth_token):
    head, _, sig = auth_token.rpartition(".")
    bad = f"{head}.{'A' if sig[0] != 'A' else 'B'}{sig[1:]}"
    r = raw_client.get("/api/runs", headers={"Authorization": f"Bearer {bad}"})
    assert r.status_code == 401


def test_stream_route_401_without_token(raw_client):
    # The live-status stream is an ordinary protected /api route: the
    # frontend's fetch-based SSE client sends the same Bearer header as
    # every other call, and there is no token-in-URL back door.
    r = raw_client.get("/api/runs/some-run/stream")
    assert r.status_code == 401
    r = raw_client.get("/api/runs/some-run/stream?token=not-a-jwt")
    assert r.status_code == 401


def test_service_secret_is_accepted(raw_client, settings):
    settings.service_secret = "test-service-secret-not-a-jwt"
    r = raw_client.get("/api/runs", headers={"Authorization": "Bearer test-service-secret-not-a-jwt"})
    assert r.status_code == 200, r.text


def test_wrong_audience_is_401(raw_client):
    tok = sign_test_token(aud="someone-else")
    r = raw_client.get("/api/runs", headers={"Authorization": f"Bearer {tok}"})
    assert r.status_code == 401


def test_incomplete_scope_is_401(raw_client):
    tok = sign_test_token(scope="requiresAdditionalAuth")
    r = raw_client.get("/api/runs", headers={"Authorization": f"Bearer {tok}"})
    assert r.status_code == 401
