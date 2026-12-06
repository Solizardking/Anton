"""Our own prover goes first; Aristotle only sees what it failed on, and only after a human confirms."""

import http.server
import json
import threading

import pytest
from fastapi.testclient import TestClient

from aristotle_api.main import create_app
from conftest import sign_test_token
from aristotle_solana.prover import ProverClient, ProverConfig, ProverError, lean_holes

LEAN = """import Mathlib

theorem easy_one (a b : Nat) : a + b = b + a := by sorry

theorem hard_one (n : Nat) : n * n >= 0 := by
  sorry
-- theorem commented : True := by sorry
"""


class FakeProver:
    """Closes `easy_one`, fails on everything else. Records what it was asked."""
    backend = "fake"

    def __init__(self, fail=False):
        self.calls, self.fail = [], fail

    def describe(self):
        return {"backend": "fake"}

    def prove(self, source, rel="x.lean", project="core", project_dir=None):
        self.calls.append((rel, project))
        if self.fail:
            raise ProverError("prover gateway answered 503: The prover scales to zero", 503)
        proved = source.replace("theorem easy_one (a b : Nat) : a + b = b + a := by sorry",
                                "theorem easy_one (a b : Nat) : a + b = b + a := by omega")
        return {"type": "result", "verified": True, "remaining": 1, "proved_source": proved, "model": "fake", "verdict": "ok"}


@pytest.fixture
def prover():
    return FakeProver()


@pytest.fixture
def pclient(settings, gw, prover):
    app = create_app(settings, gw, prover)
    with TestClient(app) as c:
        c.headers["Authorization"] = f"Bearer {sign_test_token()}"
        c.gw, c.prover, c.app_ = gw, prover, app
        yield c


def lean_bundle(client, text=LEAN):
    r = client.post("/api/bundles/upload", files=[("files", ("proj/Main.lean", text.encode()))], data={"name": "leanproj"})
    assert r.status_code == 200, r.text
    return r.json()["id"]


def payload(bid, **kw):
    return {"bundle_id": bid, "name": "clawd/lean", "scope": "supplied_code_only", "cap_credits": 10.0,
            "cancel_at_cap": True, "questions": True, **kw}


def test_lean_holes_ignores_comments():
    assert lean_holes(LEAN) == ["easy_one", "hard_one"]
    assert lean_holes("theorem t : True := trivial\n") == []


def test_submit_is_blocked_until_our_prover_ran(pclient):
    bid = lean_bundle(pclient)
    r = pclient.post("/api/runs/submit/prepare", json=payload(bid))
    assert r.status_code == 409 and "own prover first" in r.text
    assert pclient.gw.calls["submit"] == 0


def test_prover_first_applies_verified_proofs_and_narrows_what_aristotle_sees(pclient):
    bid = lean_bundle(pclient)
    rep = pclient.post(f"/api/bundles/{bid}/prover-first").json()
    assert rep["closed"] == [{"file": "Main.lean", "lemma": "easy_one"}]
    assert rep["remaining"] == [{"file": "Main.lean", "lemma": "hard_one"}]
    assert pclient.prover.calls == [("Main.lean", "mathlib")]
    text = pclient.get(f"/api/bundles/{bid}").json()
    assert "by omega" in pclient.app_.state.bundles.read_text(bid, "Main.lean")
    prep = pclient.post("/api/runs/submit/prepare", json=payload(bid)).json()
    s = prep["summary"]
    assert s["prover_first"]["remaining"] == rep["remaining"]
    assert "hard_one (Main.lean)" in s["prompt"] and "easy_one" not in s["prompt"].split("ONLY these remaining lemmas")[1]
    assert pclient.gw.calls["submit"] == 0           # prepare never contacts Aristotle
    # the human's confirmation is still required, and binds the exact lemma list
    assert pclient.post("/api/runs/submit", json=payload(bid)).status_code == 428
    r = pclient.post("/api/runs/submit", json={**payload(bid), "confirmation_token": prep["confirmation_token"]})
    assert r.status_code == 200, r.text
    assert pclient.gw.calls["submit"] == 1


def test_nothing_left_means_no_aristotle(pclient, prover):
    one = "theorem easy_one (a b : Nat) : a + b = b + a := by sorry\n"
    bid = lean_bundle(pclient, one)
    rep = pclient.post(f"/api/bundles/{bid}/prover-first").json()
    assert rep["remaining"] == []
    r = pclient.post("/api/runs/submit/prepare", json=payload(bid))
    assert r.status_code == 409 and "nothing left for Aristotle" in r.text
    assert pclient.gw.calls["submit"] == 0


def test_editing_the_bundle_after_the_prover_ran_blocks_submit(pclient):
    bid = lean_bundle(pclient)
    pclient.post(f"/api/bundles/{bid}/prover-first")
    assert pclient.put(f"/api/bundles/{bid}/spec", json={"text": "changed"}).status_code in (200, 400, 404, 409)
    pclient.app_.state.bundles.write_lean(bid, "Main.lean", pclient.app_.state.bundles.read_text(bid, "Main.lean") + "\n-- edit\n")
    pclient.app_.state.bundles.rescan(bid)
    assert pclient.post("/api/runs/submit/prepare", json=payload(bid)).status_code == 409


def test_unreachable_prover_is_reported_and_aristotle_is_not_used_instead(pclient, prover):
    prover.fail = True
    bid = lean_bundle(pclient)
    r = pclient.post(f"/api/bundles/{bid}/prover-first")
    assert r.status_code == 503 and "scales to zero" in r.text
    assert pclient.post("/api/runs/submit/prepare", json=payload(bid)).status_code == 409
    assert pclient.gw.calls["submit"] == 0


def test_no_prover_configured(settings, gw):
    with TestClient(create_app(settings, gw, ProverClient(ProverConfig()))) as c:
        c.headers["Authorization"] = f"Bearer {sign_test_token()}"
        bid = lean_bundle(c)
        r = c.post(f"/api/bundles/{bid}/prover-first")
        assert r.status_code == 503 and "no prover configured" in r.text


def test_gate_can_be_turned_off_but_defaults_on(settings, gw, prover):
    assert settings.require_prover_first is True
    settings.require_prover_first = False
    with TestClient(create_app(settings, gw, prover)) as c:
        c.headers["Authorization"] = f"Bearer {sign_test_token()}"
        bid = lean_bundle(c)
        assert c.post("/api/runs/submit/prepare", json=payload(bid)).status_code == 200


def test_non_lean_bundles_are_unaffected(pclient):
    r = pclient.post("/api/codegen", json={"run_cargo": False})
    bid = r.json()["id"]
    # prover-first does not gate non-Lean bundles; the spec-approval gate does
    # apply (codegen bundles carry a SPEC.md), so approve it first.
    assert pclient.post(f"/api/bundles/{bid}/spec/approve").status_code == 200
    assert pclient.post("/api/runs/submit/prepare", json=payload(bid)).status_code == 200


# ---- gateway client
class _Fly(http.server.BaseHTTPRequestHandler):
    seen = {}

    def log_message(self, *a):
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        _Fly.seen = {"auth": self.headers.get("Authorization"), "path": self.path, "body": body}
        if self.headers.get("Authorization") != "Bearer test-gateway-key-123456":
            self.send_response(401); self.end_headers(); return
        self.send_response(200); self.end_headers()
        for ev in ({"type": "log", "line": "x"}, {"type": "ping"},
                   {"type": "result", "kind": "prove", "verified": True, "remaining": 0, "proved_source": "theorem t : True := trivial"}):
            self.wfile.write(json.dumps(ev).encode() + b"\n")


def test_gateway_client_sends_bearer_from_env_and_parses_stream(monkeypatch):
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Fly)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        cfg = ProverConfig(gateway_url=f"http://127.0.0.1:{srv.server_port}", key_env="TEST_PROVER_KEY")
        monkeypatch.delenv("TEST_PROVER_KEY", raising=False)
        with pytest.raises(ProverError) as e:
            ProverClient(cfg).prove("theorem t : True := by sorry")
        assert "TEST_PROVER_KEY" in str(e.value) and "test-gateway-key" not in str(e.value)
        monkeypatch.setenv("TEST_PROVER_KEY", "test-gateway-key-123456")
        res = ProverClient(cfg).prove("theorem t : True := by sorry", project="core")
        assert res["verified"] and res["remaining"] == 0
        assert _Fly.seen["path"] == "/v1/prove" and _Fly.seen["auth"] == "Bearer test-gateway-key-123456"
        monkeypatch.setenv("TEST_PROVER_KEY", "wrong-key-wrong-key")
        with pytest.raises(ProverError) as e:
            ProverClient(cfg).prove("x")
        assert "wrong-key" not in str(e.value)
    finally:
        srv.shutdown()


def test_local_backend_runs_the_cli_on_a_copy(tmp_path, monkeypatch):
    fake = tmp_path / "lean-prover"
    fake.write_text('''#!/usr/bin/env python3
import json, sys
a = sys.argv
out = a[a.index("--out") + 1]; rep = a[a.index("--json") + 1]
open(out, "w").write("theorem t : True := trivial\\n")
json.dump({"verified": True, "remaining": 0, "solved": 1, "output": out, "holes": [], "model": a[a.index("--model") + 1]}, open(rep, "w"))
assert "http://127.0.0.1:8080/v1" in a and "prover" in a
''')
    fake.chmod(0o755)
    proj = tmp_path / "proj"; proj.mkdir(); (proj / "lakefile.toml").write_text("name='x'")
    cfg = ProverConfig(local_url="http://127.0.0.1:8080/v1", local_bin=str(fake))
    res = ProverClient(cfg).prove("theorem t : True := by sorry", "Main.lean", "core", proj)
    assert res["verified"] and "trivial" in res["proved_source"]
    assert not (proj / "Main.lean").exists()          # the bundle itself is untouched
