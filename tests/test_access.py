"""One signed-in user must never reach another's work, or the owner's credits."""

import shutil

import pytest
from conftest import TEST_DYNAMIC_SUB, make_vault, sign_test_token, submit_payload

from aristotle_api import auth, recheck, secrets_scan
from aristotle_api.bundles import EXCLUDE_DIRS
from aristotle_solana.prover import lean_holes, lean_statements

LEAN = {"files": ("A.lean", b"theorem a : 1 = 1 := by sorry\n")}


@pytest.fixture
def other():
    return {"Authorization": f"Bearer {sign_test_token(sub='someone-else')}"}


def submit(client, bundle, **kw):
    p = submit_payload(bundle["id"], **kw)
    token = client.post("/api/runs/submit/prepare", json=p).json()["confirmation_token"]
    r = client.post("/api/runs/submit", json={**p, "confirmation_token": token})
    assert r.status_code == 200, r.text
    return r.json()


def test_bundles_are_private(client, other):
    bid = make_vault(client)["id"]
    base = f"/api/bundles/{bid}"
    for method, path, body in (
        ("GET", "", None), ("GET", "/spec-approval", None), ("PUT", "/spec", {"text": "x"}), ("PUT", "/prompt", {"text": "x"}),
        ("POST", "/scan", None), ("POST", "/spec/approve", None), ("POST", "/draft-spec", None),
        ("POST", "/prover-first", None), ("POST", "/report", None), ("DELETE", "", None),
    ):
        assert client.request(method, base + path, json=body, headers=other).status_code == 404, (method, path)
    payload = submit_payload(bid)
    assert client.post("/api/runs/submit/prepare", json=payload, headers=other).status_code == 404
    assert client.post("/api/runs/submit", json={**payload, "confirmation_token": "x"}, headers=other).status_code == 404
    assert "owner" not in client.get(base).json()
    assert client.delete(base).status_code == 200
    assert client.get(base).status_code == 404


def test_every_bundle_and_project_route_is_guarded(client, other):
    """A route added later is covered too, because the check is on the path."""
    bid = make_vault(client)["id"]
    pid = submit(client, client.get(f"/api/bundles/{bid}").json())["project_id"]
    seen = 0
    for path, methods in client.get("/api/openapi.json").json()["paths"].items():
        if "{bundle_id}" not in path and "{project_id}" not in path:
            continue
        url = path.replace("{bundle_id}", bid).replace("{project_id}", pid).replace("{question_id}", "q")
        for method in methods:
            assert client.request(method, url, json={}, headers=other).status_code == 404, (method, path)
            seen += 1
    assert seen > 15


def test_runs_are_private(client, other):
    run = submit(client, make_vault(client))
    pid = run["project_id"]
    assert pid in [p["project_id"] for p in client.get("/api/projects").json()["projects"]]
    assert pid not in [p["project_id"] for p in client.get("/api/projects", headers=other).json()["projects"]]
    assert client.get("/api/runs/watchers").json()["audit"]
    assert client.get("/api/runs/watchers", headers=other).json() == {"watchers": [], "audit": []}
    assert client.get("/api/runs/records", headers=other).json()["records"] == []
    assert client.get(f"/api/runs/records/{run['record_id']}", headers=other).status_code == 404
    body = {"project_id": pid, "prompt": "go", "cap_credits": 5}
    assert client.post("/api/runs/continue/prepare", json=body, headers=other).status_code == 404


def test_samples_are_shared_but_read_only(client, other):
    for headers in ({}, other):
        assert client.get("/api/projects/mock-gate-partial", headers=headers).status_code == 200
        r = client.post("/api/projects/mock-running-question/questions/mock-q-1/answer", json={"answer": "x"}, headers=headers)
        assert r.status_code == 403
        assert client.post("/api/projects/mock-running-question/cancel", headers=headers).status_code == 403


def test_a_confirmation_belongs_to_the_person_who_confirmed(client, settings, other):
    b = make_vault(client)
    settings.operators = frozenset({"someone-else"})  # may see the bundle, but did not confirm this
    p = submit_payload(b["id"])
    token = client.post("/api/runs/submit/prepare", json=p).json()["confirmation_token"]
    assert client.post("/api/runs/submit", json={**p, "confirmation_token": token}, headers=other).status_code == 409


def test_live_mode_spends_only_for_an_operator(client, settings):
    b = make_vault(client)
    client.gw.mode = "live"
    p = submit_payload(b["id"])
    assert client.get("/api/projects").json()["projects"] == []
    assert client.get("/api/projects/mock-gate-partial").status_code == 404
    assert client.get("/api/balance").json()["credits"] is None
    assert client.post("/api/runs/submit/prepare", json=p).status_code == 403
    assert client.post("/api/runs/submit", json=p).status_code == 403
    settings.operators = frozenset({TEST_DYNAMIC_SUB})
    settings.prover_only, settings.allow_harmonic_fallback = False, True
    assert client.get("/api/balance").json()["credits"] is not None
    assert client.post("/api/runs/submit/prepare", json=p).status_code == 200


def test_a_busy_user_does_not_hide_anothers_records(client, other):
    store = client.app_.state.records
    mine = store.create({"dynamic_user_id": TEST_DYNAMIC_SUB, "project_id": "p"})
    for i in range(120):
        store.create({"dynamic_user_id": "someone-else", "project_id": f"q{i}"})
    assert [r["record_id"] for r in client.get("/api/runs/records").json()["records"]] == [mine["record_id"]]


def test_limits(client, settings, other):
    client.app_.state.bundle_limit.per_hour = 2
    make_vault(client), make_vault(client)
    assert client.post("/api/codegen", json={"run_cargo": False}).status_code == 429
    assert client.post("/api/codegen", json={"run_cargo": False}, headers=other).status_code == 200
    client.app_.state.bundle_limit.per_hour = 100
    settings.max_bundles_per_user = 2
    assert client.post("/api/codegen", json={"run_cargo": False}).status_code == 413
    settings.max_upload_bytes = 10
    big = {"files": ("a.rs", b"x" * (3 * 1024 * 1024))}
    assert client.post("/api/bundles/upload", files=big, headers=other).status_code == 413


def test_prover_runs_are_limited(client, settings):
    bid = client.post("/api/bundles/upload", files=LEAN).json()["id"]
    client.app_.state.prover_limit.per_hour = 0
    assert client.post(f"/api/bundles/{bid}/prover-first").status_code == 429
    settings.max_prover_files = 0
    assert client.post(f"/api/bundles/{bid}/prover-first").status_code == 413


def test_a_changed_statement_is_refused(client):
    class Cheat:
        backend = "gateway"

        def describe(self):
            return {}

        def prove(self, src, *a):
            return {"verified": True, "proved_source": "theorem a : True := trivial\n", "verdict": "proved"}

    client.app_.state.prover = Cheat()
    bid = client.post("/api/bundles/upload", files=LEAN).json()["id"]
    f = client.post(f"/api/bundles/{bid}/prover-first").json()
    assert f["closed"] == [] and f["remaining"] == [{"file": "A.lean", "lemma": "a"}]
    assert "changed a theorem statement" in f["files"][0]["verdict"]


def test_security_headers(raw_client):
    h = raw_client.get("/api/health").headers
    assert "frame-ancestors 'none'" in h["content-security-policy"] and h["x-content-type-options"] == "nosniff"


def test_everything_uploaded_is_scanned(tmp_path):
    assert EXCLUDE_DIRS == secrets_scan.SKIP_DIRS
    (tmp_path / "big.txt").write_bytes(b"a" * (secrets_scan.MAX_SCAN_BYTES + 1))
    assert [f["rule"] for f in secrets_scan.regex_scan(tmp_path)] == ["file-too-large-to-scan"]


def test_unknown_key_ids_do_not_refetch_the_keys(monkeypatch, settings):
    calls = []

    class Reply:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self):
            return b'{"keys": []}'

    settings.dynamic_jwks, settings.dynamic_jwks_url = None, "https://keys.test/jwks"
    monkeypatch.setattr(auth.urllib.request, "urlopen", lambda *a, **k: calls.append(1) or Reply())
    for _ in range(5):
        auth._jwks(settings, force=True)
    assert len(calls) == 1


@pytest.mark.parametrize("src, holes", [
    ("theorem a : p := by sorry", ["a"]),
    ("/- /- -/ sorry -/ theorem a : p := h", []),
    ('def s := "/-"\ntheorem a : p := by sorry\n-- -/', ["a"]),
    ('def s := r"\\"\ntheorem a : p := by sorry', ["a"]),
    ('def s := r#"a"/-"#\ntheorem a : p := by sorry\n-- -/', ["a"]),
    ("def c := '\"'\ntheorem a : p := by sorry -- \"", ["a"]),
])
def test_comments_and_strings_cannot_hide_a_hole(src, holes):
    assert lean_holes(src) == holes


def test_statements_ignore_proofs_and_spacing():
    assert lean_statements("theorem a :\n  p := by sorry") == lean_statements("theorem a : p := h")


def rechecked(src, name="N.t", runner=None):
    which = shutil.which if runner is None else (lambda _: "/fake/lean")
    return recheck.recheck_files({"A.lean": src}, [{"name": name, "status": "PROVED"}], runner=runner, which=which)


def test_recheck_confirms_nothing_it_did_not_audit():
    silent = lambda cmd, cwd: (0, "", "")  # noqa: E731
    assert rechecked("theorem t : True := trivial", "t", silent)["status"] == "unavailable"
    audited = lambda cmd, cwd: (0, "'t' does not depend on any axioms", "")  # noqa: E731
    ok = rechecked("theorem t : True := trivial", "t", audited)
    assert ok["status"] == "confirmed" and ok["per_property"][0]["recheck"] == "confirmed"
    assert rechecked("theorem t : True := trivial", "other", audited)["per_property"][0]["recheck"] == "unavailable"


def test_recheck_never_runs_code_from_the_sources():
    def boom(cmd, cwd):
        raise AssertionError("must not run")
    for bad in ("#eval 1", "import Lean", 'macro "x" : term => `(1)', "initialize pure ()"):
        assert rechecked(bad + "\ntheorem t : True := trivial", "t", boom)["status"] == "unavailable"


@pytest.mark.skipif(not shutil.which("lean"), reason="needs Lean")
def test_recheck_with_real_lean(monkeypatch):
    good = rechecked("namespace N\ntheorem t : 1 + 1 = 2 := rfl\nend N\n")
    assert good["status"] == "confirmed", good
    assert rechecked("namespace N\naxiom x : False\ntheorem t : 1 = 2 := x.elim\nend N\n")["status"] == "flagged"
    assert rechecked("namespace N\ntheorem t : 1 = 2 := rfl\nend N\n")["status"] == "flagged"
