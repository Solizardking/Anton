"""Dynamic JWT and service-secret gates. Uses a local JWKS fixture; no network."""

from conftest import TEST_DYNAMIC_SUB, make_vault, sign_test_token, submit_payload


def test_health_is_public(raw_client):
    r = raw_client.get("/api/health")
    assert r.status_code == 200, r.text
    assert r.json()["ok"] is True


def test_protected_route_401_without_token(raw_client):
    r = raw_client.get("/api/projects")
    assert r.status_code == 401
    assert "token" in r.json()["detail"].lower()


def test_protected_route_401_with_bad_token(raw_client):
    r = raw_client.get("/api/projects", headers={"Authorization": "Bearer not-a-jwt"})
    assert r.status_code == 401


def test_protected_route_401_tampered_token(raw_client, auth_token):
    # Flip the last character of the signature.
    bad = auth_token[:-1] + ("A" if auth_token[-1] != "A" else "B")
    r = raw_client.get("/api/projects", headers={"Authorization": f"Bearer {bad}"})
    assert r.status_code == 401


def test_stream_route_401_without_token(raw_client):
    # The live-status stream is an ordinary protected /api route: the
    # frontend's fetch-based SSE client sends the same Bearer header as
    # every other call, and there is no token-in-URL back door.
    r = raw_client.get("/api/projects/some-project/stream")
    assert r.status_code == 401
    r = raw_client.get("/api/projects/some-project/stream?token=not-a-jwt")
    assert r.status_code == 401


def test_mock_run_ok_with_test_signed_token(client):
    r = client.get("/api/projects")
    assert r.status_code == 200, r.text
    b = make_vault(client)
    p = submit_payload(b["id"], cap_credits=10)
    tok = client.post("/api/runs/submit/prepare", json=p).json()["confirmation_token"]
    res = client.post("/api/runs/submit", json={**p, "confirmation_token": tok})
    assert res.status_code == 200, res.text
    rec = client.get(f"/api/runs/records/{res.json()['record_id']}")
    assert rec.status_code == 200, rec.text
    assert rec.json()["dynamic_user_id"] == TEST_DYNAMIC_SUB
    assert rec.json()["auth_kind"] == "user"


def test_service_secret_is_accepted(raw_client, settings):
    settings.service_secret = "test-service-secret-not-a-jwt"
    r = raw_client.get("/api/projects", headers={"Authorization": "Bearer test-service-secret-not-a-jwt"})
    assert r.status_code == 200, r.text


def test_wrong_audience_is_401(raw_client):
    tok = sign_test_token(aud="someone-else")
    r = raw_client.get("/api/projects", headers={"Authorization": f"Bearer {tok}"})
    assert r.status_code == 401


def test_incomplete_scope_is_401(raw_client):
    tok = sign_test_token(scope="requiresAdditionalAuth")
    r = raw_client.get("/api/projects", headers={"Authorization": f"Bearer {tok}"})
    assert r.status_code == 401
