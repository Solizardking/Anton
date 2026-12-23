"""Gateway/OpenRouter LLM transport, Clef triage, and prover-only fail-closed.

All transports are fakes; conftest's socket guard also forbids real network.
"""

import json
import urllib.error

import pytest
from fastapi.testclient import TestClient

from aristotle_api.main import create_app
from aristotle_solana import clef as clef_mod
from aristotle_solana import codegen, llm
from conftest import TEST_DYNAMIC_SUB, sign_test_token
from test_prover_first import FakeProver, lean_bundle, payload


@pytest.fixture(autouse=True)
def _as_operator(settings):
    """These tests act as the owner. What everyone else may do is in test_access.py."""
    settings.operators = frozenset({TEST_DYNAMIC_SUB})


# ---------------------------------------------------------------- fake HTTP

class Resp:
    def __init__(self, payload):
        self._b = json.dumps(payload).encode()

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def read(self):
        return self._b


def chat_payload(text):
    return {"choices": [{"message": {"content": text}}]}


class RecordingOpener:
    """Answers chat completions; optionally fails for URLs containing `fail_for`."""

    def __init__(self, text="{}", fail_for=None):
        self.calls, self.text, self.fail_for = [], text, fail_for

    def __call__(self, req, timeout=None):
        body = json.loads(req.data)
        self.calls.append({"url": req.full_url, "auth": req.headers.get("Authorization"), "body": body})
        if self.fail_for and self.fail_for in req.full_url:
            raise urllib.error.HTTPError(req.full_url, 502, "bad gateway", None, None)
        return Resp(chat_payload(self.text))


# ---------------------------------------------------------------- llm providers

def test_no_key_is_a_clear_error():
    with pytest.raises(llm.NoKeyConfigured) as e:
        llm.chat_completion([{"role": "user", "content": "x"}], "claude-opus-5-5", env={})
    assert "GATEWAY_API_KEY" in str(e.value) and "OPENROUTER_API_KEY" in str(e.value)


def test_gateway_is_primary_with_gateway_key():
    op = RecordingOpener('{"ok": true}')
    env = {"GATEWAY_API_KEY": "gw-key", "OPENROUTER_API_KEY": "or-key"}
    out = llm.chat_completion([{"role": "user", "content": "x"}], "claude-opus-5-5", env=env, opener=op)
    assert out == '{"ok": true}'
    assert len(op.calls) == 1
    c = op.calls[0]
    assert c["url"] == "https://gateway.clawdcompute.us/v1/chat/completions"
    assert c["auth"] == "Bearer gw-key" and c["body"]["model"] == "claude-opus-5-5"  # gateway id unmapped


def test_openrouter_key_doubles_as_gateway_key_then_direct_fallback_maps_model():
    op = RecordingOpener("done", fail_for="gateway.clawdcompute.us")
    env = {"OPENROUTER_API_KEY": "or-key"}
    out = llm.chat_completion([{"role": "user", "content": "x"}], "claude-opus-5-5", env=env, opener=op)
    assert out == "done"
    assert [c["url"] for c in op.calls] == [
        "https://gateway.clawdcompute.us/v1/chat/completions",
        "https://openrouter.ai/api/v1/chat/completions",
    ]
    assert op.calls[1]["body"]["model"] == "anthropic/claude-opus-4.5"  # OPENROUTER_MODEL_MAP
    assert op.calls[1]["auth"] == "Bearer or-key"


def test_custom_gateway_url_and_slashed_model_passthrough():
    providers = llm.select_providers({"GATEWAY_API_KEY": "k", "CLAWD_GATEWAY_URL": "https://gw.example/v1/"})
    assert providers[0].endpoint() == "https://gw.example/v1/chat/completions"
    orp = llm.Provider("openrouter", llm.OPENROUTER_URL, "k")
    assert orp.model_id("openrouter/cloudflare/clef") == "openrouter/cloudflare/clef"


# ---------------------------------------------------------------- codegen

GEN_JSON = json.dumps({"crate_name": "gen_core", "lib_rs": "pub fn f() {}",
                       "requirements": [{"id": "r1", "text": "f works"}]})


def test_llm_generate_uses_gateway_not_anthropic(tmp_path, monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.setenv("GATEWAY_API_KEY", "gw-key")
    op = RecordingOpener(GEN_JSON)
    monkeypatch.setattr("urllib.request.urlopen", op)
    out = codegen.llm_generate("a vault", tmp_path / "gen")
    assert (out / "src" / "lib.rs").read_text() == "pub fn f() {}"
    assert op.calls[0]["url"].startswith("https://gateway.clawdcompute.us/")
    assert "anthropic" not in op.calls[0]["url"]


def test_llm_generate_without_any_key_exits_clearly(tmp_path, monkeypatch):
    for k in ("ANTHROPIC_API_KEY", "GATEWAY_API_KEY", "OPENROUTER_API_KEY"):
        monkeypatch.delenv(k, raising=False)
    with pytest.raises(SystemExit) as e:
        codegen.llm_generate("a vault", tmp_path / "gen")
    assert "GATEWAY_API_KEY" in str(e.value) and "ANTHROPIC" not in str(e.value).upper().replace("ANTHROPIC IS NO LONGER", "")


# ---------------------------------------------------------------- clef

def test_clef_decide_parses_choice_and_triage_options():
    op = RecordingOpener('{"choice": "retry_prover", "confidence": 0.8, "score": null, "rationale": "close"}')
    c = clef_mod.ClefClient(env={"OPENROUTER_API_KEY": "or-key"}, opener=op)
    d = c.triage_remaining(closed=2, remaining=[{"lemma": "hard_one", "file": "Main.lean"}], prover_only=True)
    assert d["choice"] == "retry_prover" and d["confidence"] == 0.8
    sent = op.calls[0]["body"]
    assert sent["model"] == "openrouter/cloudflare/clef"
    assert "escalate_harmonic" not in sent["messages"][-1]["content"]  # not an option in prover-only mode
    d2 = clef_mod.ClefClient(env={"OPENROUTER_API_KEY": "or-key"}, opener=RecordingOpener(
        '{"choice": "yes", "confidence": 1.5, "rationale": "y"}')).decide("is it ready?")
    assert d2["choice"] == "yes" and d2["confidence"] == 1.0  # clamped


def test_clef_rejects_off_menu_choice():
    op = RecordingOpener('{"choice": "whatever", "confidence": 0.1}')
    c = clef_mod.ClefClient(env={"OPENROUTER_API_KEY": "or-key"}, opener=op)
    with pytest.raises(clef_mod.ClefError):
        c.decide("pick", ["a", "b"])


# ---------------------------------------------------------------- prover-only gate

class LiveDouble:
    """A live-mode (Harmonic-shaped) gateway double. Records billed calls."""

    mode = "live"

    def __init__(self):
        self.calls = {"submit": 0, "continue": 0}

    def key_configured(self):
        return True

    async def balance(self):
        return {"credits": 500.0, "small_credits": 500000, "small_credits_per_credit": 1000}

    async def get_project(self, pid):
        return {"id": pid, "name": "x"}

    async def submit(self, *a):
        self.calls["submit"] += 1
        return {"project_id": "p1", "task_id": "t1"}

    async def continue_project(self, *a):
        self.calls["continue"] += 1
        return {"project_id": "p1", "task_id": "t2"}


@pytest.fixture
def live_client(settings):
    def make(prover=None, clef=None, **over):
        for k, v in over.items():
            setattr(settings, k, v)
        gw = LiveDouble()
        app = create_app(settings, gw, prover or FakeProver(), clef)
        c = TestClient(app)
        c.headers["Authorization"] = f"Bearer {sign_test_token()}"
        c.gw, c.app_ = gw, app
        return c
    return make


def test_prover_only_blocks_remaining_lemmas_fail_closed(live_client):
    c = live_client()
    bid = lean_bundle(c)
    c.post(f"/api/bundles/{bid}/prover-first")
    r = c.post("/api/runs/submit/prepare", json=payload(bid))
    assert r.status_code == 409 and "prover-only mode" in r.text and "could not verify" in r.text
    assert c.gw.calls["submit"] == 0


def test_prover_only_blocks_non_lean_bundles(live_client):
    c = live_client()
    bid = c.post("/api/codegen", json={"run_cargo": False}).json()["id"]
    assert c.post(f"/api/bundles/{bid}/spec/approve").status_code == 200
    r = c.post("/api/runs/submit/prepare", json=payload(bid))
    assert r.status_code == 409 and "prover-only mode" in r.text
    assert c.gw.calls["submit"] == 0


def test_harmonic_needs_both_opt_ins(live_client):
    # prover_only off but fallback not explicitly on: still blocked
    c = live_client(prover_only=False)
    bid = lean_bundle(c)
    c.post(f"/api/bundles/{bid}/prover-first")
    assert c.post("/api/runs/submit/prepare", json=payload(bid)).status_code == 409
    assert c.gw.calls["submit"] == 0
    # both opt-ins: the old prover-first narrowing behaviour returns
    c2 = live_client(prover_only=False, allow_harmonic_fallback=True)
    bid2 = lean_bundle(c2)
    c2.post(f"/api/bundles/{bid2}/prover-first")
    r = c2.post("/api/runs/submit/prepare", json=payload(bid2))
    assert r.status_code == 200, r.text
    assert "hard_one (Main.lean)" in r.json()["summary"]["prompt"]


def test_prover_only_blocks_continue(live_client):
    c = live_client()
    body = {"project_id": "p1", "prompt": "go", "cap_credits": 10.0, "cancel_at_cap": False, "questions": False}
    r = c.post("/api/runs/continue/prepare", json=body)
    assert r.status_code == 409 and "prover-only mode" in r.text
    assert c.gw.calls["continue"] == 0


def test_settings_defaults_are_prover_only(settings):
    assert settings.prover_only is True and settings.allow_harmonic_fallback is False
    assert settings.clef_model == "openrouter/cloudflare/clef"


def test_clef_advice_is_recorded_in_prover_first_report(settings, gw):
    class FakeClef:
        def triage_remaining(self, *, closed, remaining, prover_only):
            return {"choice": "fail_closed", "confidence": 0.9, "model": "fake-clef",
                    "closed_seen": closed, "remaining_seen": len(remaining), "prover_only": prover_only}

    app = create_app(settings, gw, FakeProver(), FakeClef())
    with TestClient(app) as c:
        c.headers["Authorization"] = f"Bearer {sign_test_token()}"
        bid = lean_bundle(c)
        rep = c.post(f"/api/bundles/{bid}/prover-first").json()
    assert rep["clef_advice"]["choice"] == "fail_closed"
    assert rep["clef_advice"]["remaining_seen"] == 1 and rep["clef_advice"]["prover_only"] is True
