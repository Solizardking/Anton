"""The only place that talks to Aristotle.

LiveGateway uses aristotlelib (>=3.4) and aristotle_solana.agent. MockGateway is an in-memory stand-in
used by default (ARISTOTLE_MODE=mock) and by every test, so nothing here reaches the network unless the
operator opts into live mode.

Deliberately absent: any method that buys credits, sets or returns an API key, or answers a question on
its own. Questions are answered only through answer_question(), which only the HTTP endpoint calls with
text a human typed.
"""

from __future__ import annotations

import asyncio
import itertools
import time
import tomllib
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Protocol

from aristotle_solana import agent as sol_agent


class PaymentRequired(Exception):
    """Aristotle answered 402. The server halts billed actions and reports it; it never tries to pay."""


class GatewayError(Exception):
    def __init__(self, message: str, status_code: int = 502):
        super().__init__(message)
        self.status_code = status_code


TERMINAL = {"COMPLETE", "COMPLETE_WITH_ERRORS", "OUT_OF_BUDGET", "FAILED", "CANCELED"}


def web_url(project_id: str) -> str:
    return f"https://aristotle.harmonic.fun/projects/{project_id}?view=props"


class Gateway(Protocol):
    mode: str

    def key_configured(self) -> bool: ...
    async def balance(self) -> dict: ...
    async def list_projects(self) -> list[dict]: ...
    async def get_project(self, project_id: str) -> dict: ...
    async def list_tasks(self, project_id: str) -> list[dict]: ...
    async def properties(self, project_id: str) -> list[dict]: ...
    async def questions(self, project_id: str) -> list[dict]: ...
    async def answer_question(self, project_id: str, question_id: str, answer: str) -> dict: ...
    async def submit(self, project_dir: Path, prompt: str, name: str, questions: bool) -> dict: ...
    async def continue_project(self, project_id: str, prompt: str, questions: bool) -> dict: ...
    async def cancel(self, project_id: str) -> dict: ...
    async def artifact_sources(self, project_id: str) -> dict: ...  # {relpath: Lean source} for recheck


def _iso(v: Any) -> str | None:
    if v is None:
        return None
    if isinstance(v, datetime):
        # aristotlelib returns naive datetimes that are already UTC; astimezone() would read them as host-local.
        if v.tzinfo is None:
            v = v.replace(tzinfo=timezone.utc)
        return v.astimezone(timezone.utc).isoformat()
    return str(v)


def _enum(v: Any) -> str | None:
    if v is None:
        return None
    return getattr(v, "value", None) if isinstance(getattr(v, "value", None), str) else getattr(v, "name", str(v))


# --------------------------------------------------------------------------------------------- live


class LiveGateway:
    mode = "live"

    def __init__(self) -> None:
        import aristotlelib  # noqa: F401  (fail fast if the SDK is missing)

    def key_configured(self) -> bool:
        # Only asks the SDK *where* a key would come from. Never reads, returns or logs the key itself.
        from aristotlelib.api_request import api_key_source

        try:
            return api_key_source() is not None
        except Exception:
            return False

    async def _call(self, coro):
        from aristotlelib import AristotleAPIError

        try:
            return await coro
        except AristotleAPIError as e:
            if getattr(e, "status_code", None) == 402:
                raise PaymentRequired("Aristotle returned 402 Payment Required.") from None
            raise GatewayError(f"Aristotle API error ({getattr(e, 'status_code', None)}): {e}",
                               status_code=getattr(e, "status_code", None) or 502) from None

    async def balance(self) -> dict:
        from aristotlelib.billing import get_credit_balance

        b = await self._call(get_credit_balance())
        per = b.credit_display_config.small_credits_per_credit
        return {"status": "available", "small_credits": b.credits, "small_credits_per_credit": per,
                "credits": b.credits / per, "paid_credits": b.paid_credits / per,
                "free_credits": b.free_credits / per, "granted_credits": b.granted_credits / per,
                "next_expiry_at": _iso(b.next_expiry_at), "observed_at": _iso(b.observed_at)}

    @staticmethod
    def _project(p) -> dict:
        return {"project_id": p.project_id, "name": p.description, "status": p.status.name,
                "latest_run_status": _enum(p.latest_run_status), "created_at": _iso(p.created_at),
                "last_updated": _iso(p.last_updated), "web_url": web_url(p.project_id)}

    @staticmethod
    def _task(t) -> dict:
        return {"task_id": t.agent_task_id, "status": _enum(t.status), "percent_complete": t.percent_complete,
                "description": t.description, "output_summary": t.output_summary,
                "budget_failure_reason": t.budget_failure_reason_name, "created_at": _iso(t.created_at),
                "last_updated_at": _iso(t.last_updated_at)}

    async def list_projects(self) -> list[dict]:
        from aristotlelib import Project

        projects, _ = await self._call(Project.list_projects(limit=50))
        return [self._project(p) for p in projects]

    async def get_project(self, project_id: str) -> dict:
        from aristotlelib import Project

        return self._project(await self._call(Project.from_id(project_id)))

    async def _tasks(self, project_id: str, limit: int = 20):
        from aristotlelib import Project

        project = await self._call(Project.from_id(project_id))
        tasks, _ = await self._call(project.get_tasks(limit=limit))
        return project, tasks

    async def list_tasks(self, project_id: str) -> list[dict]:
        _, tasks = await self._tasks(project_id)
        return [self._task(t) for t in tasks]

    async def properties(self, project_id: str) -> list[dict]:
        # Reuses the package: Declaration API, FAILED labelled UNRESOLVED like the web app.
        return await self._call(sol_agent.properties_async(project_id))

    async def _question_objs(self, project_id: str):
        from aristotlelib import Question

        _, tasks = await self._tasks(project_id, limit=1)
        if not tasks:
            return []
        t = tasks[0]
        return await self._call(Question.list_for_task(t.agent_task_id, run_live=t.live))

    async def questions(self, project_id: str) -> list[dict]:
        return [{"question_id": q.question_id, "task_id": q.agent_task_id, "content": q.content,
                 "suggestions": list(q.suggestions), "state": q.state, "response": q.response,
                 "created_at": _iso(q.created_at)} for q in await self._question_objs(project_id)]

    async def answer_question(self, project_id: str, question_id: str, answer: str) -> dict:
        for q in await self._question_objs(project_id):
            if q.question_id == question_id:
                await self._call(q.answer(answer))
                return {"question_id": question_id, "state": q.state}
        raise GatewayError("question not found on the latest task", 404)

    async def submit(self, project_dir: Path, prompt: str, name: str, questions: bool) -> dict:
        from aristotlelib import AgentQuestionsSetting, Project

        setting = AgentQuestionsSetting.TIMEOUT_15_MIN if questions else AgentQuestionsSetting.DISABLED
        project = await self._call(Project.create_from_directory(
            prompt=prompt, project_dir=str(project_dir), name=name, agent_questions_setting=setting))
        tasks, _ = await self._call(project.get_tasks(limit=1))
        return {"project_id": project.project_id, "task_id": tasks[0].agent_task_id if tasks else None,
                "web_url": web_url(project.project_id)}

    async def continue_project(self, project_id: str, prompt: str, questions: bool) -> dict:
        from aristotlelib import AgentQuestionsSetting, Project

        setting = AgentQuestionsSetting.TIMEOUT_15_MIN if questions else AgentQuestionsSetting.DISABLED
        project = await self._call(Project.from_id(project_id))
        task = await self._call(project.ask(prompt, agent_questions_setting=setting))
        return {"project_id": project_id, "task_id": task.agent_task_id, "web_url": web_url(project_id)}

    async def artifact_sources(self, project_id: str) -> dict:
        # The SDK surface used here exposes artifact *paths* on properties, not
        # downloadable contents; report none rather than inventing a download.
        return {}

    async def cancel(self, project_id: str) -> dict:
        _, tasks = await self._tasks(project_id, limit=1)
        if not tasks:
            raise GatewayError("project has no task to cancel", 404)
        t = tasks[0]
        if _enum(t.status) in TERMINAL:
            return {"project_id": project_id, "task_id": t.agent_task_id, "status": _enum(t.status), "canceled": False}
        await self._call(t.cancel())
        return {"project_id": project_id, "task_id": t.agent_task_id, "status": "CANCELED", "canceled": True}


# --------------------------------------------------------------------------------------------- mock


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class MockGateway:
    """In-memory Aristotle. Credits drain while a mock task runs so the cap watcher can be exercised."""

    mode = "mock"
    SMALL_PER_CREDIT = 100

    def __init__(self, *, clock=time.monotonic, run_seconds: float = 45.0, credits_per_second: float = 2.0,
                 starting_credits: float = 500.0, seed: bool = True) -> None:
        self.clock = clock
        self.run_seconds = run_seconds
        self.rate = credits_per_second
        self.spent_small = 0
        self.start_small = int(starting_credits * self.SMALL_PER_CREDIT)
        self.projects: dict[str, dict] = {}
        self.calls: dict[str, int] = {"submit": 0, "continue": 0, "answer": 0, "cancel": 0}
        self.answers: list[tuple[str, str, str]] = []
        self._ids = itertools.count(1)
        if seed:
            self._seed()

    # -- helpers
    def key_configured(self) -> bool:
        return False  # mock mode never uses a key

    def _task(self, status: str, summary: str = "", started: float | None = None, props_final=None,
              props_running=None, prompt: str = "") -> dict:
        return {"task_id": f"mock-task-{next(self._ids)}", "status": status, "summary": summary,
                "started": started, "props_final": props_final or [], "props_running": props_running or [],
                "prompt": prompt, "created_at": _now_iso(), "questions": [], "billed_small": 0}

    def _seed(self) -> None:
        vault_props = [
            {"name": "no_panic", "status": "PROVED", "evidence": None, "why": None, "source": "src/lib.rs:1", "artifacts": []},
            {"name": "daily_cap_invariant", "status": "PROVED", "evidence": None, "why": None, "source": "src/lib.rs:94", "artifacts": []},
            {"name": "trade_cap", "status": "PROVED", "evidence": None, "why": None, "source": "src/lib.rs:94", "artifacts": []},
            {"name": "error_is_noop", "status": "REFUTED", "evidence": "COUNTEREXAMPLE",
             "why": "MOCK DATA: agent_settle with proceeds overflowing balance returns Err(Overflow) after loss_today was updated.",
             "source": "src/lib.rs:130", "artifacts": ["counterexamples/error_is_noop.rs"]},
            {"name": "window_monotone", "status": "UNRESOLVED", "evidence": None,
             "why": "MOCK DATA: run budget exhausted before this property was closed.", "source": "src/lib.rs:70", "artifacts": []},
        ]
        t1 = self._task("COMPLETE", "MOCK DATA: 3 proved, 1 refuted, 1 unresolved.", props_final=vault_props)
        self.projects["mock-vault-complete"] = {"project_id": "mock-vault-complete", "name": "clawd/risk_vault (mock)",
                                                "created_at": _now_iso(), "tasks": [t1]}
        gate_props = [
            {"name": "a_trade_cap", "status": "PROVED", "evidence": None, "why": None, "source": "risk_gate.sv:80", "artifacts": []},
            {"name": "a_window_cap", "status": "REFUTED", "evidence": "COUNTEREXAMPLE",
             "why": "MOCK DATA: spent = 1_900_000, request 500_000 -> spent = 2_400_000 > MAX_WINDOW_SPEND.",
             "source": "risk_gate.sv:77", "artifacts": ["cex/a_window_cap_tb.sv", "cex/a_window_cap.vcd"]},
            {"name": "a_tripped_blocks", "status": "IN_PROGRESS", "evidence": None, "why": None, "source": "risk_gate.sv:83", "artifacts": []},
        ]
        t2 = self._task("OUT_OF_BUDGET", "MOCK DATA: stopped at the budget.", props_final=gate_props)
        self.projects["mock-gate-partial"] = {"project_id": "mock-gate-partial", "name": "clawd/risk_gate-bug (mock)",
                                              "created_at": _now_iso(), "tasks": [t2]}
        t3 = self._task("IN_PROGRESS", "", started=self.clock(), prompt="seed",
                        props_final=[{"name": "no_panic", "status": "PROVED", "evidence": None, "why": None,
                                      "source": None, "artifacts": []}],
                        props_running=[{"name": "no_panic", "status": "IN_PROGRESS", "evidence": None, "why": None,
                                        "source": None, "artifacts": []}])
        t3["questions"] = [{"question_id": "mock-q-1", "task_id": t3["task_id"],
                            "content": "MOCK QUESTION: Should `now` be treated as strictly increasing across calls, or only non-decreasing as SPEC.md says?",
                            "suggestions": ["Non-decreasing, as SPEC.md says.", "Strictly increasing."],
                            "state": "PENDING", "response": None, "created_at": _now_iso()}]
        t3["hold"] = True  # stays running until its question is answered or it is canceled
        self.projects["mock-running-question"] = {"project_id": "mock-running-question",
                                                  "name": "clawd/risk_vault-q (mock)", "created_at": _now_iso(),
                                                  "tasks": [t3]}

    def _tick(self) -> None:
        now = self.clock()
        for p in self.projects.values():
            t = p["tasks"][-1]
            if t["status"] not in ("IN_PROGRESS", "QUEUED") or t["started"] is None:
                continue
            elapsed = now - t["started"]
            billed = int(min(elapsed, self.run_seconds) * self.rate * self.SMALL_PER_CREDIT)
            self.spent_small += billed - t["billed_small"]
            t["billed_small"] = billed
            if elapsed >= self.run_seconds and not t.get("hold"):
                t["status"] = "COMPLETE"
                t["summary"] = "MOCK DATA: mock run finished."

    def _p(self, project_id: str) -> dict:
        self._tick()
        if project_id not in self.projects:
            raise GatewayError("project not found", 404)
        return self.projects[project_id]

    def _view(self, p: dict) -> dict:
        t = p["tasks"][-1]
        return {"project_id": p["project_id"], "name": p["name"],
                "status": "RUNNING" if t["status"] in ("IN_PROGRESS", "QUEUED") else "IDLE",
                "latest_run_status": t["status"], "created_at": p["created_at"], "last_updated": _now_iso(),
                "web_url": web_url(p["project_id"])}

    # -- gateway API
    async def balance(self) -> dict:
        self._tick()
        small = max(0, self.start_small - self.spent_small)
        return {"status": "available", "small_credits": small, "small_credits_per_credit": self.SMALL_PER_CREDIT,
                "credits": small / self.SMALL_PER_CREDIT, "paid_credits": 0.0, "free_credits": 0.0,
                "granted_credits": small / self.SMALL_PER_CREDIT, "next_expiry_at": None, "observed_at": _now_iso(),
                "mock": True}

    async def list_projects(self) -> list[dict]:
        self._tick()
        return [self._view(p) for p in reversed(list(self.projects.values()))]

    async def get_project(self, project_id: str) -> dict:
        return self._view(self._p(project_id))

    async def list_tasks(self, project_id: str) -> list[dict]:
        p = self._p(project_id)
        return [{"task_id": t["task_id"], "status": t["status"],
                 "percent_complete": None, "description": t["prompt"][:200], "output_summary": t["summary"],
                 "budget_failure_reason": None, "created_at": t["created_at"], "last_updated_at": _now_iso()}
                for t in reversed(p["tasks"])]

    async def properties(self, project_id: str) -> list[dict]:
        p = self._p(project_id)
        t = p["tasks"][-1]
        if t["status"] in ("IN_PROGRESS", "QUEUED"):
            return [dict(x) for x in t["props_running"]]
        if t["status"] == "CANCELED":
            return [dict(x, status="UNRESOLVED") if x["status"] == "IN_PROGRESS" else dict(x) for x in t["props_running"]]
        return [dict(x) for x in t["props_final"]]

    async def questions(self, project_id: str) -> list[dict]:
        return [dict(q) for q in self._p(project_id)["tasks"][-1]["questions"]]

    async def answer_question(self, project_id: str, question_id: str, answer: str) -> dict:
        t = self._p(project_id)["tasks"][-1]
        for q in t["questions"]:
            if q["question_id"] == question_id:
                if q["state"] != "PENDING":
                    raise GatewayError("question is already closed", 409)
                self.calls["answer"] += 1
                self.answers.append((project_id, question_id, answer))
                q["state"], q["response"] = "ANSWERED", answer
                t["hold"] = False
                return {"question_id": question_id, "state": "ANSWERED"}
        raise GatewayError("question not found on the latest task", 404)

    @staticmethod
    def _requested(project_dir: Path) -> list[str]:
        f = project_dir / "aristotle.toml"
        if f.exists():
            try:
                return list(tomllib.loads(f.read_text()).get("requested_properties", {}).keys())
            except tomllib.TOMLDecodeError:
                pass
        return ["requirement_1"]

    async def submit(self, project_dir: Path, prompt: str, name: str, questions: bool) -> dict:
        self.calls["submit"] += 1
        names = self._requested(project_dir)
        bug = any("DEMO_CAP_BUG" in f.read_text(errors="ignore") for f in project_dir.rglob("*.f"))
        final = []
        for n in names:
            status = "PROVED"
            if bug and n in {"a_window_cap", "R-2", "window_cap"}:
                status = "REFUTED"
            final.append({"name": n, "status": status, "evidence": "COUNTEREXAMPLE" if status == "REFUTED" else None,
                          "why": "MOCK DATA" if status == "REFUTED" else None, "source": None, "artifacts": []})
        running = [dict(x, status="IN_PROGRESS", evidence=None, why=None) for x in final]
        pid = f"mock-{next(self._ids):04d}"
        t = self._task("IN_PROGRESS", started=self.clock(), props_final=final, props_running=running, prompt=prompt)
        self.projects[pid] = {"project_id": pid, "name": name, "created_at": _now_iso(), "tasks": [t]}
        return {"project_id": pid, "task_id": t["task_id"], "web_url": web_url(pid)}

    async def continue_project(self, project_id: str, prompt: str, questions: bool) -> dict:
        p = self._p(project_id)
        if p["tasks"][-1]["status"] in ("IN_PROGRESS", "QUEUED"):
            raise GatewayError("project is running; wait or cancel before continuing", 409)
        self.calls["continue"] += 1
        prev = p["tasks"][-1]
        final = [dict(x, status="PROVED" if x["status"] in {"UNRESOLVED", "IN_PROGRESS"} else x["status"])
                 for x in prev["props_final"]]
        running = [dict(x) for x in prev["props_final"]]
        t = self._task("IN_PROGRESS", started=self.clock(), props_final=final, props_running=running, prompt=prompt)
        p["tasks"].append(t)
        return {"project_id": project_id, "task_id": t["task_id"], "web_url": web_url(project_id)}

    async def artifact_sources(self, project_id: str) -> dict:
        # Mock artifacts: the seeded complete project carries a small Lean proof file.
        if project_id == "mock-vault-complete":
            return {"proofs/Vault.lean": "theorem no_panic : True := trivial\n"
                                         "theorem daily_cap_invariant : True := trivial\n"
                                         "theorem trade_cap : True := trivial\n"}
        return {}

    async def cancel(self, project_id: str) -> dict:
        p = self._p(project_id)
        t = p["tasks"][-1]
        if t["status"] in TERMINAL:
            return {"project_id": project_id, "task_id": t["task_id"], "status": t["status"], "canceled": False}
        self.calls["cancel"] += 1
        t["status"] = "CANCELED"
        t["summary"] = "Canceled."
        for q in t["questions"]:
            if q["state"] == "PENDING":
                q["state"] = "UNANSWERED"
        return {"project_id": project_id, "task_id": t["task_id"], "status": "CANCELED", "canceled": True}


async def maybe_await(x):
    if asyncio.iscoroutine(x):
        return await x
    return x
