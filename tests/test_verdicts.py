import asyncio
import enum
import sys
import types

from aristotle_api import verdicts


def test_status_passthrough_and_only_proved_is_pass():
    for status, kind in [("PROVED", "proved"), ("REFUTED", "refuted"), ("UNRESOLVED", "unresolved"),
                         ("IN_PROGRESS", "in_progress"), ("REMOVED", "removed"), ("WEIRD", "unknown")]:
        v = verdicts.property_view({"name": "p", "status": status}, "COMPLETE")
        assert v["status"] == status  # exactly as returned
        assert v["kind"] == kind
        assert v["is_pass"] is (status == "PROVED")


def test_partial_runs_are_no_verdict():
    for s in ("OUT_OF_BUDGET", "COMPLETE_WITH_ERRORS"):
        tv = verdicts.task_view(s)
        assert tv == {**tv, "status": s, "label": "no verdict / partial", "has_verdict": False, "partial": True}
        props = [verdicts.property_view({"name": "a", "status": "PROVED"}, s)]
        summ = verdicts.summarize(props, s)
        assert summ["all_proved"] is False and summ["overall"] == "no verdict / partial"
        assert props[0]["final"] is False


def test_complete_all_proved():
    props = [verdicts.property_view({"name": "a", "status": "PROVED"}, "COMPLETE")]
    assert verdicts.summarize(props, "COMPLETE")["all_proved"] is True
    for s in ("FAILED", "CANCELED", "IN_PROGRESS", None):
        assert verdicts.task_view(s)["has_verdict"] is False


def test_api_partial_project_never_shows_pass(client):
    d = client.get("/api/projects/mock-gate-partial").json()
    assert d["run"]["status"] == "OUT_OF_BUDGET" and d["run"]["label"] == "no verdict / partial"
    assert d["summary"]["all_proved"] is False
    names = {p["name"]: p for p in d["properties"]}
    assert names["a_window_cap"]["status"] == "SIMULATED: REFUTED"
    assert d["counterexamples"][0]["name"] == "a_window_cap"
    assert "cex/a_window_cap.vcd" in d["artifacts"]


def test_api_complete_project_statuses_exact(client):
    d = client.get("/api/projects/mock-vault-complete").json()
    st = {p["name"]: p["status"] for p in d["properties"]}
    assert st["error_is_noop"] == "SIMULATED: REFUTED" and st["window_monotone"] == "SIMULATED: UNRESOLVED" \
        and st["no_panic"] == "SIMULATED: PROVED"
    assert d["simulated"] and not d["summary"]["all_proved"] and not any(p["is_pass"] for p in d["properties"])
    assert d["summary"]["overall"] == "simulated run: nothing was verified"


def test_live_properties_via_package_label_failed_unresolved(monkeypatch):
    """LiveGateway.properties goes through aristotle_solana.agent and a mocked aristotlelib Declaration API."""

    class S(enum.Enum):
        PROVED = 3
        REFUTED = 2
        FAILED = 6

    class E(enum.Enum):
        COUNTEREXAMPLE = 1

    class D:
        def __init__(self, name, status, ev=None):
            self.name, self.status, self.evidence = name, status, ev
            self.evidence_message, self.failure_message = ("cex" if ev else None), None
            self.source_file, self.source_line, self.artifact_paths = "src/lib.rs", 1, []

    class Declaration:
        @staticmethod
        async def list_all_for_project(pid, declaration_type=None):
            return [D("a", S.PROVED), D("b", S.REFUTED, E.COUNTEREXAMPLE), D("c", S.FAILED)]

    decl = types.ModuleType("aristotlelib.declaration")
    decl.Declaration = Declaration
    decl.DeclarationType = types.SimpleNamespace(PROPERTY=1)
    fake = types.ModuleType("aristotlelib")

    class APIErr(Exception):
        status_code = None

    fake.AristotleAPIError = APIErr
    monkeypatch.setitem(sys.modules, "aristotlelib", fake)
    monkeypatch.setitem(sys.modules, "aristotlelib.declaration", decl)
    from aristotle_api.gateway import LiveGateway

    props = asyncio.run(LiveGateway().properties("p1"))
    assert [p["status"] for p in props] == ["PROVED", "REFUTED", "UNRESOLVED"]
    assert props[1]["evidence"] == "COUNTEREXAMPLE"


def test_live_402_becomes_payment_required(monkeypatch):
    fake = types.ModuleType("aristotlelib")

    class APIErr(Exception):
        def __init__(self, m, status_code=None):
            super().__init__(m)
            self.status_code = status_code

    fake.AristotleAPIError = APIErr
    monkeypatch.setitem(sys.modules, "aristotlelib", fake)
    from aristotle_api.gateway import LiveGateway, PaymentRequired

    async def go():
        async def c():
            raise APIErr("pay", 402)

        await LiveGateway()._call(c())

    try:
        asyncio.run(go())
        raise AssertionError("no PaymentRequired")
    except PaymentRequired:
        pass
