"""One signed-in person must never reach another's work."""

import pytest
from conftest import finish, make_vault, start, upload

from anton_api import auth, secrets_scan
from anton_api.bundles import EXCLUDE_DIRS

LEAN = {"Main.lean": "theorem easy : True := by sorry\n"}


def test_every_route_with_an_id_is_guarded(client, other):
    """A route added later is covered too, because the check is on the path."""
    b = make_vault(client)
    run = finish(client, start(client, b["id"]))
    seen = 0
    for path, methods in client.get("/api/openapi.json").json()["paths"].items():
        if "{bundle_id}" not in path and "{run_id}" not in path:
            continue
        for method in methods:
            r = client.request(method, path.replace("{bundle_id}", b["id"]).replace("{run_id}", run["id"]), json={}, headers=other)
            assert r.status_code == 404, (method, path)
            seen += 1
    assert seen >= 15
    assert client.get("/api/runs", headers=other).json()["runs"] == [] and client.get("/api/bundles", headers=other).json()["bundles"] == []
    assert client.get("/api/runs", params={"bundle_id": b["id"]}, headers=other).json()["runs"] == []
    assert "owner" not in client.get(f"/api/bundles/{b['id']}").json()


def test_an_operator_sees_everything(client, settings, other):
    b = make_vault(client)
    settings.operators = frozenset({"someone-else"})
    assert client.get(f"/api/bundles/{b['id']}", headers=other).status_code == 200


def test_delete(client):
    b = make_vault(client)
    assert client.get("/api/bundles").json()["bundles"][0]["has_lean"]
    assert client.delete(f"/api/bundles/{b['id']}").status_code == 200
    assert client.get(f"/api/bundles/{b['id']}").status_code == 404 and client.get("/api/bundles").json()["bundles"] == []


def test_a_busy_person_does_not_hide_anothers_runs(client):
    store = client.app_.state.runs
    mine = store.create("test-user-1", "b", kind="prove", status="COMPLETE")
    for _ in range(120):
        store.create("someone-else", "b", kind="prove", status="COMPLETE")
    assert [r["id"] for r in client.get("/api/runs").json()["runs"]] == [mine["id"]]


def test_files_cannot_be_reached_outside_the_project(client):
    bid = upload(client, LEAN)["id"]
    for path in ("../meta.json", "/etc/passwd", "a/../../meta.json", ""):
        assert client.get(f"/api/bundles/{bid}/file", params={"path": path}).status_code == 404, path
        assert client.put(f"/api/bundles/{bid}/lean", json={"path": path.ljust(6, "x"), "text": "x"}).status_code in (400, 404), path
    for path in ("SPEC.md", "../../evil.lean", ".git/x.lean", "a b.lean"):
        assert client.put(f"/api/bundles/{bid}/lean", json={"path": path, "text": "x"}).status_code in (400, 404, 422), path
    r = client.post("/api/bundles/upload", files=[("files", ("../../x.lean", b"x")), ("files", ("y", b"y"))])
    assert r.status_code == 400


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


def test_runs_are_limited(client, settings):
    bid = upload(client, LEAN)["id"]
    client.app_.state.run_limit.per_hour = 0
    assert client.post(f"/api/bundles/{bid}/runs").status_code == 429
    settings.max_lean_files = 0
    assert client.post(f"/api/bundles/{bid}/runs").status_code == 413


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


@pytest.mark.parametrize("name", ["GATEWAY_API_KEY", "OPENROUTER_API_KEY", "LEAN_PROVER_API_KEY", "ANTON_SERVICE_SECRET"])
def test_keys_never_leave(client, prover, monkeypatch, name):
    secret = "not-a-real-key-1234567890"
    monkeypatch.setenv(name, secret)
    prover.fail = RuntimeError(f"upstream said {secret}")
    run = finish(client, start(client, upload(client, LEAN)["id"]))
    for path in ("/api/health", "/api/setup", "/api/runs", f"/api/runs/{run['id']}", f"/api/runs/{run['id']}/report"):
        assert secret not in client.get(path).text
    from anton_api.redact import redact
    assert secret not in redact(f"x {secret} y") and "abcdefgh" not in redact("mbg_live_abcdefghijk lpk_abcdefghijk")
