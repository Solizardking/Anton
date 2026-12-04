import re
from pathlib import Path

from fastapi.routing import APIRoute

PURCHASE = re.compile(r"(?i)(buy|purchase|checkout|top-?up|billing|payment|pay\b|invoice|subscribe|credits?/(add|grant))")
ROOT = Path(__file__).resolve().parent.parent


def test_no_purchase_routes(client):
    routes = [r for r in client.app_.routes if isinstance(r, APIRoute)]
    assert routes
    for r in routes:
        assert not PURCHASE.search(r.path), r.path
        assert not PURCHASE.search(r.name or ""), r.name


def test_balance_is_read_only(client):
    methods = {m for r in client.app_.routes if isinstance(r, APIRoute) and r.path == "/api/balance" for m in r.methods}
    assert methods == {"GET"}
    assert client.post("/api/balance").status_code == 405


def test_gateway_has_no_purchase_method():
    from aristotle_api.gateway import LiveGateway, MockGateway

    for cls in (LiveGateway, MockGateway):
        for name in dir(cls):
            assert not PURCHASE.search(name), f"{cls.__name__}.{name}"


def test_frontend_has_no_purchase_ui():
    src = ROOT / "frontend" / "src"
    if not src.exists():
        return
    rx = re.compile(r"(?i)\b(buy|purchase|checkout|top[- ]?up)\b")
    for f in src.rglob("*.ts*"):
        for i, line in enumerate(f.read_text().splitlines(), 1):
            assert not rx.search(line) or "no purchase" in line.lower(), f"{f}:{i}: {line}"
