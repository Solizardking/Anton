import pytest
from conftest import TEST_DYNAMIC_SUB, make_vault, submit_payload

from aristotle_api.confirm import ConfirmationError, ConfirmationStore


@pytest.fixture(autouse=True)
def _as_operator(settings):
    """These tests act as the owner. What everyone else may do is in test_access.py."""
    settings.operators = frozenset({TEST_DYNAMIC_SUB})


def _prepare(client, payload):
    r = client.post("/api/runs/submit/prepare", json=payload)
    assert r.status_code == 200, r.text
    return r.json()


def test_submit_without_token_is_refused(client):
    b = make_vault(client)
    r = client.post("/api/runs/submit", json=submit_payload(b["id"]))
    assert r.status_code == 428
    assert client.gw.calls["submit"] == 0


def test_prepare_shows_summary_and_submit_with_token_works(client):
    b = make_vault(client)
    p = submit_payload(b["id"])
    prep = _prepare(client, p)
    s = prep["summary"]
    assert s["project_name"] == "clawd/test" and s["scope"] == "supplied_code_only"
    assert s["cap_credits"] == 10.0 and s["estimated_max_spend_credits"] == 10.0
    assert s["balance_credits"] == 500.0 and s["file_count"] >= 5
    assert "verify only the code supplied" in s["prompt"]
    assert client.gw.calls["submit"] == 0  # prepare never submits
    r = client.post("/api/runs/submit", json={**p, "confirmation_token": prep["confirmation_token"]})
    assert r.status_code == 200, r.text
    assert r.json()["cap_watch"]["cancel_at_cap"] is True
    assert client.gw.calls["submit"] == 1


def test_token_is_one_time(client):
    b = make_vault(client)
    p = submit_payload(b["id"])
    tok = _prepare(client, p)["confirmation_token"]
    assert client.post("/api/runs/submit", json={**p, "confirmation_token": tok}).status_code == 200
    r = client.post("/api/runs/submit", json={**p, "confirmation_token": tok})
    assert r.status_code == 409
    assert client.gw.calls["submit"] == 1


def test_token_bound_to_exact_payload_and_burned_on_mismatch(client):
    b = make_vault(client)
    p = submit_payload(b["id"], cap_credits=10.0)
    tok = _prepare(client, p)["confirmation_token"]
    for change in ({"cap_credits": 20.0}, {"name": "other"}, {"scope": "code_and_wiring"},
                   {"cancel_at_cap": False}, {"prompt": "something else"}):
        r = client.post("/api/runs/submit", json={**p, **change, "confirmation_token": tok})
        assert r.status_code == 409
    # burned by the first mismatch: even the right payload is refused now
    assert client.post("/api/runs/submit", json={**p, "confirmation_token": tok}).status_code == 409
    assert client.gw.calls["submit"] == 0


def test_bundle_edit_after_confirm_invalidates_token(client):
    b = make_vault(client)
    p = submit_payload(b["id"])
    tok = _prepare(client, p)["confirmation_token"]
    assert client.put(f"/api/bundles/{b['id']}/spec", json={"text": b["spec"] + "\n- extra\n"}).status_code == 200
    assert client.post("/api/runs/submit", json={**p, "confirmation_token": tok}).status_code == 409
    assert client.gw.calls["submit"] == 0


def test_token_for_submit_cannot_continue(client):
    b = make_vault(client)
    tok = _prepare(client, submit_payload(b["id"]))["confirmation_token"]
    r = client.post("/api/runs/continue", json={"project_id": "mock-vault-complete", "prompt": "go",
                                                  "cap_credits": 10, "confirmation_token": tok})
    assert r.status_code == 409
    assert client.gw.calls["continue"] == 0


def test_continue_needs_confirmation(client):
    body = {"project_id": "mock-vault-complete", "prompt": "Continue from partial progress.", "cap_credits": 5}
    assert client.post("/api/runs/continue", json=body).status_code == 428
    prep = client.post("/api/runs/continue/prepare", json=body).json()
    assert prep["summary"]["project_id"] == "mock-vault-complete" and client.gw.calls["continue"] == 0
    r = client.post("/api/runs/continue", json={**body, "confirmation_token": prep["confirmation_token"]})
    assert r.status_code == 200, r.text
    assert client.gw.calls["continue"] == 1


def test_secret_finding_blocks_submit(client):
    fake_key = "AKIA" + "ABCDEFGHIJKLMNOP"
    files = [("files", ("proj/src/lib.rs", b"pub fn f() {}\n", "text/plain")),
             ("files", ("proj/config.rs", f'const K: &str = "{fake_key}";\n'.encode(), "text/plain"))]
    r = client.post("/api/bundles/upload", files=files, data={"name": "leaky"})
    assert r.status_code == 200, r.text
    b = r.json()
    assert b["scan"]["clean"] is False
    assert all(fake_key not in str(f) for f in b["scan"]["findings"])  # never echo the secret
    r = client.post("/api/runs/submit/prepare", json=submit_payload(b["id"]))
    assert r.status_code == 409 and "secret scan" in r.json()["detail"]
    assert client.gw.calls["submit"] == 0


def test_no_auto_chaining(client, clock):
    b = make_vault(client)
    p = submit_payload(b["id"], cap_credits=400)
    tok = _prepare(client, p)["confirmation_token"]
    pid = client.post("/api/runs/submit", json={**p, "confirmation_token": tok}).json()["project_id"]
    clock.advance(1000)
    d = client.get(f"/api/projects/{pid}").json()
    assert d["run"]["status"] == "COMPLETE"
    client.get(f"/api/projects/{pid}/fix-prompt")
    with client.stream("GET", f"/api/projects/{pid}/stream") as s:
        body = "".join(s.iter_text())
    assert "event: done" in body
    assert client.gw.calls["submit"] == 1 and client.gw.calls["continue"] == 0


def test_402_halts_billed_actions(client, monkeypatch):
    from aristotle_api.gateway import PaymentRequired

    async def boom():
        raise PaymentRequired("402")

    monkeypatch.setattr(client.gw, "balance", boom)
    r = client.get("/api/balance")
    assert r.status_code == 402 and "no purchase" in r.json()["detail"]
    b = make_vault(client)
    assert client.post("/api/runs/submit/prepare", json=submit_payload(b["id"])).status_code == 423
    assert client.get("/api/health").json()["halted"]


def test_confirmation_store_expiry():
    t = [0.0]
    s = ConfirmationStore(ttl_seconds=10, clock=lambda: t[0])
    tok, _ = s.issue("submit", {"a": 1})
    t[0] = 11
    try:
        s.consume(tok, "submit", {"a": 1})
        raise AssertionError("expired token accepted")
    except ConfirmationError as e:
        assert "expired" in str(e)


def test_cap_above_max_refused(client):
    b = make_vault(client)
    r = client.post("/api/runs/submit/prepare", json=submit_payload(b["id"], cap_credits=10**9))
    assert r.status_code == 400
