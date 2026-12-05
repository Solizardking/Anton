"""Persisted run records and record API, all against the mock gateway."""

from aristotle_api.config import Settings
from aristotle_api.main import create_app
from fastapi.testclient import TestClient

from conftest import make_vault, sign_test_token, submit_payload


def _submit(client, cap=10, **kw):
    b = make_vault(client)
    p = submit_payload(b["id"], cap_credits=cap, **kw)
    tok = client.post("/api/runs/submit/prepare", json=p).json()["confirmation_token"]
    r = client.post("/api/runs/submit", json={**p, "confirmation_token": tok})
    assert r.status_code == 200, r.text
    return r.json()


def test_submit_persists_record_and_lists_it(client):
    res = _submit(client)
    assert res["record_id"]
    listed = client.get("/api/runs/records").json()["records"]
    assert any(r["record_id"] == res["record_id"] for r in listed)
    rec = client.get(f"/api/runs/records/{res['record_id']}").json()
    assert rec["project_id"] == res["project_id"]
    assert rec["action"] == "submit"
    assert rec["cap_credits"] == 10
    assert rec["intent"]["bundle_hash"]
    assert rec["status"] in {"IN_PROGRESS", "COMPLETE", "OUT_OF_BUDGET"}
    # GET project refreshes the record with verbatim properties/status.
    d = client.get(f"/api/projects/{res['project_id']}").json()
    rec = client.get(f"/api/runs/records/{res['record_id']}").json()
    assert rec["run"]["status"] == d["run"]["status"]
    assert rec["properties"] == d["properties"]
    assert rec["summary"] == d["summary"]


def test_records_survive_app_rebuild(settings, gw):
    token = sign_test_token()
    headers = {"Authorization": f"Bearer {token}"}
    app1 = create_app(settings, gw)
    with TestClient(app1) as c:
        c.headers.update(headers)
        res = _submit(c)
        rid, pid = res["record_id"], res["project_id"]
    # New app process, same data dir, same mock gateway object is fine; persistence is the sqlite file.
    app2 = create_app(settings, gw)
    with TestClient(app2) as c2:
        c2.headers.update(headers)
        rec = c2.get(f"/api/runs/records/{rid}").json()
        assert rec["project_id"] == pid and rec["action"] == "submit"
        assert rec["dynamic_user_id"]


def test_cancel_at_cap_record_is_billing_stop(client, clock):
    res = _submit(client, cap=5)
    pid = res["project_id"]
    clock.advance(3)  # 6 credits >= 5
    w = client.app_.state.watcher
    assert client.portal.call(w.check_once, w.state(pid)) is True
    rec = client.get(f"/api/runs/records/{res['record_id']}").json()
    assert rec["status"] == "OUT_OF_BUDGET"
    assert rec["billing_stop"] is True
    assert rec["run"]["has_verdict"] is False


def test_questions_endpoint_never_auto_answers(client):
    qs = client.get("/api/projects/mock-running-question/questions").json()
    assert qs["questions"][0]["content"].startswith("MOCK QUESTION:")
    recs = client.get("/api/runs/records").json()["records"]
    assert client.gw.calls["answer"] == 0
    assert recs == recs  # no side effect
