#!/usr/bin/env python3
"""Smoke-test a running app (default via the Vite proxy). Refuses to run unless the backend is in mock mode.

The API needs a login. Start the backend with ARISTOTLE_SERVICE_SECRET set to any value, and run this with the same one."""

import json
import os
import sys
import time
import urllib.error
import urllib.request

BASE = (sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:5173").rstrip("/") + "/api"
SECRET = os.environ.get("ARISTOTLE_SERVICE_SECRET", "")
if not SECRET:
    sys.exit("set ARISTOTLE_SERVICE_SECRET to the value the backend was started with")
HEADERS = {"content-type": "application/json", "authorization": f"Bearer {SECRET}"}


def req(method, path, body=None, expect=200):
    data = json.dumps(body).encode() if body is not None else None
    r = urllib.request.Request(BASE + path, data=data, method=method, headers=HEADERS)
    try:
        with urllib.request.urlopen(r, timeout=60) as resp:
            code, text = resp.status, resp.read().decode()
    except urllib.error.HTTPError as e:
        code, text = e.code, e.read().decode()
    assert code == expect, f"{method} {path}: {code} != {expect}: {text[:300]}"
    print(f"ok  {method:4} {path} -> {code}")
    return json.loads(text) if text and text[0] in "[{" else text


h = req("GET", "/health")
if h["mode"] != "mock":
    sys.exit("refusing: backend is not in mock mode")
print("    health:", {k: h[k] for k in ("mode", "api_key_configured", "cargo", "gitleaks", "halted")})
print("    balance:", req("GET", "/balance")["credits"])
for p in req("GET", "/projects")["projects"]:
    print(f"    {p['project_id']:24} {p['latest_run_status']:14} {p['run']['label']}")
d = req("GET", "/projects/mock-gate-partial")
print("    partial run:", d["run"]["label"], "|", d["summary"]["overall"], "|", [(x["name"], x["status"]) for x in d["properties"]])
qs = req("GET", "/projects/mock-running-question/questions")["questions"]
print("    question (verbatim):", qs[0]["content"])
b = req("POST", "/codegen", {"name": "risk_vault", "extra_requirements": ["The owner key never changes."], "run_cargo": True})
print("    codegen:", b["id"], b["kind"], len(b["files"]), "files; cargo:", b["cargo"]["ok"], "; scan clean:", b["scan"]["clean"], b["scan"]["engines"])
payload = {"bundle_id": b["id"], "name": "clawd/risk_vault-smoke", "scope": "supplied_code_only", "cap_credits": 6,
           "cancel_at_cap": True, "questions": True}
req("POST", "/runs/submit", payload, expect=409)  # refused: the spec is not approved yet
req("POST", f"/bundles/{b['id']}/spec/approve", {"approved": True})
req("POST", "/runs/submit", payload, expect=428)
prep = req("POST", "/runs/submit/prepare", payload)
s = prep["summary"]
print("    confirm summary:", {k: s[k] for k in ("project_name", "scope", "cap_credits", "estimated_max_spend_credits", "balance_credits", "file_count")})
req("POST", "/runs/submit", {**payload, "cap_credits": 7, "confirmation_token": prep["confirmation_token"]}, expect=409)
prep = req("POST", "/runs/submit/prepare", payload)
res = req("POST", "/runs/submit", {**payload, "confirmation_token": prep["confirmation_token"]})
req("POST", "/runs/submit", {**payload, "confirmation_token": prep["confirmation_token"]}, expect=409)
pid = res["project_id"]
print("    submitted (mock):", pid)
with urllib.request.urlopen(urllib.request.Request(f"{BASE}/projects/{pid}/stream", headers=HEADERS), timeout=30) as sse:
    first = b""
    while b"\n\n" not in first:
        first += sse.read(1)
print("    SSE first event:", first.decode().strip().splitlines()[0])
for _ in range(15):
    time.sleep(1)
    w = req("GET", f"/projects/{pid}")["cap_watch"]
    if w["state"] != "watching":
        break
print("    cap watcher:", w["state"], f"spent {w['spent_credits']:.1f}/{w['cap_credits']}")
assert w["state"] == "canceled_at_cap", w
print("    run after cap:", req("GET", f"/projects/{pid}")["run"])
fx = req("GET", "/projects/mock-vault-complete/fix-prompt")
print("    fix proposal:", fx["fix_prompt"][:90], "...")
ans = req("POST", f"/projects/mock-running-question/questions/{qs[0]['question_id']}/answer",
          {"answer": "Non-decreasing, as SPEC.md says. (typed by smoke test operator)"})
print("    answered:", ans)
print("SMOKE OK")
