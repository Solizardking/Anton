"""The client, against a small server that speaks lean-prover's protocol."""

import http.server
import json
import threading

import pytest

from anton.prover import ProverClient, ProverConfig, ProverError, Stopped

KEY = "lpk_" + "test-key-that-must-not-leak"


@pytest.fixture
def server(monkeypatch):
    monkeypatch.setenv("LEAN_PROVER_API_KEY", KEY)
    seen, replies = [], []

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            seen.append((self.path, self.headers["Authorization"], body))
            code, events = replies.pop(0)
            data = "".join(json.dumps(e) + "\n" for e in events).encode()
            self.send_response(code)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            seen.append((self.path, self.headers["Authorization"], None))
            data = json.dumps({"lean": "Lean 4.36.0", "projects": ["core"], "model": "m", "model_ready": False, "busy": True}).encode()
            self.send_response(200)
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *a):
            pass

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    client = ProverClient(ProverConfig(url=f"http://127.0.0.1:{srv.server_port}", busy_retry=0.01, busy_wait=5, timeout=5))
    yield client, seen, replies
    srv.shutdown()


def test_prove_and_verify(server):
    client, seen, replies = server
    lines = []
    replies += [(200, [{"type": "log", "line": "working"}, {"type": "ping"}, {"type": "result", "proved_source": "x"}]),
                (200, [{"type": "result", "build_ok": True}])]
    assert client.prove("src", project="mathlib", say=lines.append)["proved_source"] == "x"
    assert client.verify("new", "old")["build_ok"] and lines == ["working"]
    assert seen[0][:2] == ("/v1/prove", f"Bearer {KEY}") and seen[0][2]["project"] == "mathlib"
    assert seen[1][0] == "/v1/verify" and seen[1][2]["original"] == "old"


def test_it_waits_while_the_prover_is_busy(server):
    client, seen, replies = server
    lines = []
    replies += [(429, [{"error": "busy: one job at a time"}]), (200, [{"type": "result", "build_ok": True}])]
    assert client.verify("s", say=lines.append)["build_ok"] and "busy" in lines[0]
    client.cfg.busy_wait = 0
    replies.append((429, [{"error": "busy"}]))
    with pytest.raises(ProverError, match="429"):
        client.verify("s")


def test_failures_are_errors_not_verdicts(server):
    client, _, replies = server
    for reply in ((401, [{"error": "unauthorized"}]), (200, [{"type": "error", "error": "boom"}]), (200, [{"type": "log", "line": "x"}]), (200, [])):
        replies.append(reply)
        with pytest.raises(ProverError) as e:
            client.verify("s")
        assert KEY not in str(e.value)


def test_stop(server):
    client, _, replies = server
    replies.append((200, [{"type": "ping"}, {"type": "result", "build_ok": True}]))
    asked = iter([False, True])
    with pytest.raises(Stopped):
        client.verify("s", stop=lambda: next(asked))


def test_status_sends_no_key(server, monkeypatch):
    client, seen, _ = server
    s = client.status()
    assert s["reachable"] and s["busy"] and s["ready"] and seen[-1][1] is None and KEY not in json.dumps(s)
    client.status()
    assert len(seen) == 1  # remembered for a while
    down = ProverClient(ProverConfig(url="http://127.0.0.1:9"))
    assert down.status()["reachable"] is False


def test_not_set_up(monkeypatch):
    with pytest.raises(ProverError, match="no prover is set up"):
        ProverClient(ProverConfig()).verify("s")
    with pytest.raises(ProverError, match="not set on this server"):
        ProverClient(ProverConfig(url="http://127.0.0.1:9")).verify("s")
    assert not ProverClient(ProverConfig()).ready and not ProverClient(ProverConfig(url="http://x")).ready
