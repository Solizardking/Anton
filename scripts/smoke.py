#!/usr/bin/env python3
"""Uses a running Anton the way a person would. Creates one project and deletes it again.

  ANTON_SERVICE_SECRET=<the server's value> python3 scripts/smoke.py [http://127.0.0.1:8000]

With a prover set up on the server it also does a full run of the vault and expects all 11 rules to be proved.
"""

import json
import os
import sys
import time
import urllib.error
import urllib.request

BASE = (sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8000").rstrip("/") + "/api"
SECRET = os.environ.get("ANTON_SERVICE_SECRET") or sys.exit("set ANTON_SERVICE_SECRET to the value the server was started with")


def call(method, path, body=None, expect=200, secret=SECRET):
    r = urllib.request.Request(BASE + path, method=method, data=None if body is None else json.dumps(body).encode(),
                               headers={"content-type": "application/json", "authorization": f"Bearer {secret}"})
    try:
        with urllib.request.urlopen(r, timeout=60) as resp:
            code, text = resp.status, resp.read().decode()
    except urllib.error.HTTPError as e:
        code, text = e.code, e.read().decode()
    assert code == expect, f"{method} {path}: got {code}, expected {expect}: {text[:300]}"
    print(f"ok  {method} {path} {code}")
    return json.loads(text)


assert call("GET", "/health")["ok"]
call("GET", "/runs", expect=401, secret="wrong")
prover = call("GET", "/setup")["prover"]
b = call("POST", "/codegen", {"name": "smoke_vault"})
assert b["scan"]["clean"] and len(b["approval"]["rules"]) == 11 and b["cargo"]["ok"] is not False, b["cargo"]
try:
    call("POST", f"/bundles/{b['id']}/runs", expect=409)  # not approved yet
    call("POST", f"/bundles/{b['id']}/approve", {"hash": b["approval"]["hash"]})
    if not prover["ready"]:
        call("POST", f"/bundles/{b['id']}/runs", expect=503)
        print("no prover is set up here, so no run was made")
    else:
        run = call("POST", f"/bundles/{b['id']}/runs", expect=202)
        while run["run"]["active"]:
            time.sleep(3)
            run = call("GET", f"/runs/{run['id']}")
        for p in run.get("properties", []):
            print("   ", p["status"], p["name"], p["why"] or "")
        assert run["summary"]["overall"] == "all 11 proved", run.get("error") or run["summary"]
        assert "all 11 proved" in call("GET", f"/runs/{run['id']}/report")["markdown"].lower()
finally:
    call("DELETE", f"/bundles/{b['id']}")
print("SMOKE OK")
