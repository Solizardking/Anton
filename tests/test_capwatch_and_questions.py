import asyncio

import pytest
from conftest import TEST_DYNAMIC_SUB, make_vault, submit_payload


@pytest.fixture(autouse=True)
def _as_operator(settings):
    """These tests act as the owner. What everyone else may do is in test_access.py."""
    settings.operators = frozenset({TEST_DYNAMIC_SUB})


def _submit(client, cap, **kw):
    b = make_vault(client)
    p = submit_payload(b["id"], cap_credits=cap, **kw)
    tok = client.post("/api/runs/submit/prepare", json=p).json()["confirmation_token"]
    r = client.post("/api/runs/submit", json={**p, "confirmation_token": tok})
    assert r.status_code == 200, r.text
    return r.json()["project_id"]


def _check(client, pid):
    w = client.app_.state.watcher
    return client.portal.call(w.check_once, w.state(pid))


def test_cancel_at_cap_default_on(client, clock):
    pid = _submit(client, cap=5)
    st = client.app_.state.watcher.state(pid)
    assert st["cancel_at_cap"] is True
    clock.advance(1)  # 2 credits
    assert _check(client, pid) is False
    clock.advance(2)  # 6 credits >= 5
    assert _check(client, pid) is True
    assert st["state"] == "canceled_at_cap"
    d = client.get(f"/api/projects/{pid}").json()
    # Presented as a billing stop, not a verification verdict. The gateway task was canceled.
    assert d["run"]["status"] == "OUT_OF_BUDGET"
    assert d["run"]["has_verdict"] is False and d["run"]["label"] == "no verdict / partial"
    assert d["billing_stop"] is True
    assert client.gw.calls["cancel"] == 1


def test_cap_disabled_only_when_asked(client, clock):
    pid = _submit(client, cap=5, cancel_at_cap=False)
    clock.advance(10)
    assert _check(client, pid) is False
    assert client.gw.calls["cancel"] == 0


def test_balance_unreadable_cancels(client, clock, monkeypatch):
    pid = _submit(client, cap=50)

    async def broken():
        raise RuntimeError("nope")

    monkeypatch.setattr(client.gw, "balance", broken)
    assert _check(client, pid) is True
    assert client.app_.state.watcher.state(pid)["state"] == "canceled_at_cap"


def test_questions_verbatim_and_only_human_answers(client, clock):
    d = client.get("/api/projects/mock-running-question").json()
    q = d["questions"][0]
    assert q["content"].startswith("MOCK QUESTION: Should `now` be treated")
    # Reading, streaming, time passing: nothing answers it.
    clock.advance(10_000)
    client.get("/api/projects/mock-running-question")
    client.get("/api/projects/mock-running-question/questions")
    assert client.gw.calls["answer"] == 0
    assert client.post(f"/api/projects/mock-running-question/questions/{q['question_id']}/answer",
                       json={"answer": ""}).status_code == 422
    typed = "  Non-decreasing; equal timestamps are allowed.  "
    r = client.post(f"/api/projects/mock-running-question/questions/{q['question_id']}/answer", json={"answer": typed})
    assert r.status_code == 200
    assert client.gw.answers == [("mock-running-question", q["question_id"], typed)]  # sent verbatim


def test_upload_rejects_path_traversal(client):
    r = client.post("/api/bundles/upload", files=[("files", ("../evil.rs", b"x", "text/plain"))])
    assert r.status_code == 400


def test_codegen_returns_spec_and_manifest(client):
    b = make_vault(client, extra_requirements=["The owner key never changes."])
    assert "R-12 `extra_1`" in b["spec"]
    assert b["manifest"]["requested_properties"]["extra_1"]["kind"] == "natural_language"
    assert b["scan"]["clean"] is True and b["kind"] == "rust"
    assert b["cargo"]["ran"] is False


def test_codegen_with_cargo_gate(client):
    import shutil

    if not shutil.which("cargo"):
        return
    b = make_vault(client, run_cargo=True)
    assert b["cargo"]["ran"] and b["cargo"]["ok"], b["cargo"]["log"]
    assert not any(f["path"].startswith("target/") for f in b["files"])
