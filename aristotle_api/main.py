"""FastAPI app. All routes live under /api. See README.md "Safety model"."""

from __future__ import annotations

import asyncio
import json
import logging
import re
import shutil
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from pydantic import BaseModel, Field, field_validator

from aristotle_solana import agent as sol_agent
from aristotle_solana import codegen
from aristotle_solana.prover import ProverClient, ProverError, lean_holes

from . import __version__, redact, verdicts
from .auth import AuthError, authenticate, is_public_path
from .bundles import BundleError, BundleStore
from .capwatch import CapWatcher
from .config import Settings
from .confirm import ConfirmationError, ConfirmationStore
from .gateway import TERMINAL, GatewayError, LiveGateway, MockGateway, PaymentRequired
from .records import RunStore

log = logging.getLogger("aristotle_api")

SCOPES = {
    "supplied_code_only": "Scope: verify only the code supplied in this project. Do not model or verify external "
                          "dependencies, deployment, or code that is not in the upload.",
    "code_and_wiring": "Scope: verify the supplied code, and also report on the integration notes in WIRING.md "
                       "where present, stating every assumption.",
}
U64_MAX = 2**64 - 1
PID_RE = re.compile(r"^[A-Za-z0-9_\-]{1,80}$")


# ------------------------------------------------------------------------------------------ models

class CodegenRequest(BaseModel):
    name: str = "risk_vault"
    max_trade_lamports: int = Field(500_000_000, gt=0, le=U64_MAX)
    max_daily_lamports: int = Field(2_000_000_000, gt=0, le=U64_MAX)
    max_daily_loss_lamports: int = Field(1_000_000_000, gt=0, le=U64_MAX)
    day_seconds: int = Field(86_400, gt=0, le=10**9)
    extra_requirements: list[str] = Field(default_factory=list, max_length=50)
    run_cargo: bool = True

    @field_validator("name")
    @classmethod
    def _name(cls, v: str) -> str:
        if not re.fullmatch(r"[a-z_][a-z0-9_]{0,63}", v):
            raise ValueError("name must be a snake_case Rust crate name")
        return v

    @field_validator("extra_requirements")
    @classmethod
    def _reqs(cls, v: list[str]) -> list[str]:
        out = [r.strip() for r in v if r.strip()]
        if any(len(r) > 2000 for r in out):
            raise ValueError("each requirement must be under 2000 characters")
        return out


class TextUpdate(BaseModel):
    text: str = Field(max_length=200_000)


class SubmitPayload(BaseModel):
    bundle_id: str
    name: str = Field(min_length=1, max_length=120)
    prompt: str | None = Field(None, max_length=50_000)
    scope: Literal["supplied_code_only", "code_and_wiring"] = "supplied_code_only"
    cap_credits: float = Field(gt=0)
    cancel_at_cap: bool = True
    questions: bool = True


class SubmitRequest(SubmitPayload):
    confirmation_token: str = ""


class ContinuePayload(BaseModel):
    project_id: str
    prompt: str = Field(min_length=1, max_length=50_000)
    cap_credits: float = Field(gt=0)
    cancel_at_cap: bool = True
    questions: bool = True


class ContinueRequest(ContinuePayload):
    confirmation_token: str = ""


class AnswerRequest(BaseModel):
    answer: str = Field(min_length=1, max_length=10_000)


# ------------------------------------------------------------------------------------------ app

def create_app(settings: Settings | None = None, gateway=None, prover=None) -> FastAPI:
    settings = settings or Settings.from_env()
    if gateway is None:
        gateway = LiveGateway() if settings.mode == "live" else MockGateway()
    redact.install()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        yield
        await app.state.watcher.shutdown()

    app = FastAPI(title="Aristotle agent API", version=__version__, lifespan=lifespan,
                  docs_url="/api/docs", openapi_url="/api/openapi.json", redoc_url=None)
    app.state.settings = settings
    app.state.gw = gateway
    app.state.prover = prover if prover is not None else ProverClient()
    app.state.bundles = BundleStore(settings.data_dir)
    app.state.confirm = ConfirmationStore(settings.confirm_ttl_seconds)
    def _on_watch_update(st: dict) -> None:
        billing_stop = st.get("state") == "canceled_at_cap"
        status = "OUT_OF_BUDGET" if billing_stop else None
        fields = {"cap_watch": {k: v for k, v in st.items() if k != "events"}, "billing_stop": billing_stop}
        if billing_stop:
            fields["status"] = "OUT_OF_BUDGET"
            fields["run"] = verdicts.task_view("OUT_OF_BUDGET")
        elif isinstance(st.get("state"), str) and st["state"].startswith("finished:"):
            fields["status"] = st["state"].split(":", 1)[1]
        app.state.records.update_by_project(st["project_id"], **fields)

    app.state.watcher = CapWatcher(gateway, settings.cap_poll_seconds, on_update=_on_watch_update)
    app.state.halted = None
    app.state.runs = []  # in-memory audit of billed actions (also persisted via records)
    if settings.runs_table:
        app.state.records = RunStore(table=settings.runs_table, region=settings.aws_region)
    else:
        app.state.records = RunStore(settings.data_dir / "runs.sqlite")

    @app.middleware("http")
    async def require_auth(request: Request, call_next):
        if is_public_path(request.url.path, request.method):
            return await call_next(request)
        try:
            request.state.principal = authenticate(request, settings)
        except AuthError as exc:
            return JSONResponse({"detail": exc.detail}, status_code=401)
        return await call_next(request)

    # CORS must be added last so it is the outermost middleware and 401s get ACAO headers.
    app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origins, allow_methods=["GET", "POST", "PUT"],
                       allow_headers=["authorization", "content-type"], allow_credentials=False)

    # ---- errors (all messages pass through redact)
    def _err(status: int, msg: str) -> JSONResponse:
        return JSONResponse({"detail": redact.redact(msg)}, status_code=status)

    @app.exception_handler(PaymentRequired)
    async def _402(request: Request, exc: PaymentRequired):
        app.state.halted = {"at": time.time(), "reason": str(exc)}
        log.error("Aristotle returned 402; billed actions halted until restart")
        return _err(402, "Aristotle returned 402 Payment Required. Stopped: no retry, no purchase. "
                         "Billed actions are halted until the server restarts. Tell the owner.")

    @app.exception_handler(GatewayError)
    async def _gw(request: Request, exc: GatewayError):
        code = exc.status_code if 400 <= exc.status_code < 600 else 502
        return _err(code, str(exc))

    @app.exception_handler(BundleError)
    async def _bundle(request: Request, exc: BundleError):
        return _err(exc.status_code, str(exc))

    @app.exception_handler(ConfirmationError)
    async def _confirm(request: Request, exc: ConfirmationError):
        return _err(exc.status_code, str(exc))

    def _actor(request: Request) -> dict:
        p = getattr(request.state, "principal", None)
        if p is None:
            return {}
        return {"dynamic_user_id": p.user_id, "auth_kind": p.kind}

    def _visible_record(rec: dict, request: Request) -> bool:
        p = getattr(request.state, "principal", None)
        if p is None:
            return False
        if p.kind == "service":
            return True
        return rec.get("dynamic_user_id") == p.user_id

    def _pid(project_id: str) -> str:
        if not PID_RE.match(project_id):
            raise HTTPException(400, "bad project id")
        return project_id

    def _not_halted() -> None:
        if app.state.halted:
            raise HTTPException(423, "billed actions are halted after a 402 from Aristotle; restart the server after "
                                     "the owner has reviewed it")

    def _cap(c: float) -> None:
        if c > settings.max_cap_credits:
            raise HTTPException(400, f"cap exceeds ARISTOTLE_MAX_CAP_CREDITS ({settings.max_cap_credits})")

    # ---- read-only
    @app.get("/api/health")
    async def health():
        return {"ok": True, "version": __version__, "mode": gateway.mode,
                "api_key_configured": bool(gateway.key_configured()),
                "cargo": bool(shutil.which("cargo")), "gitleaks": bool(shutil.which("gitleaks")),
                "halted": app.state.halted, "default_cap_credits": settings.default_cap_credits,
                "max_cap_credits": settings.max_cap_credits, "cap_poll_seconds": settings.cap_poll_seconds,
                "scopes": {k: v for k, v in SCOPES.items()}}

    @app.get("/api/balance")
    async def balance():
        return await gateway.balance()

    @app.get("/api/projects")
    async def projects():
        items = await gateway.list_projects()
        for p in items:
            p["run"] = verdicts.task_view(p.get("latest_run_status"))
        return {"projects": items}

    def _presented_status(project_id: str, gateway_status: str | None) -> str | None:
        st = app.state.watcher.state(project_id)
        if st and st.get("state") == "canceled_at_cap":
            return "OUT_OF_BUDGET"
        recs = app.state.records.list_by_project(project_id)
        if recs and recs[0].get("billing_stop"):
            return "OUT_OF_BUDGET"
        return gateway_status

    async def _sync_record(project_id: str, detail: dict) -> None:
        props = detail.get("properties") or []
        recs = app.state.records.list_by_project(project_id)
        if not recs:
            return
        fields = {
            "status": detail["run"]["status"],
            "run": detail["run"],
            "summary": detail["summary"],
            "properties": props,
            "questions": detail.get("questions") or [],
            "cap_watch": detail.get("cap_watch"),
            "billing_stop": detail["run"]["status"] == "OUT_OF_BUDGET",
        }
        app.state.records.update(recs[0]["record_id"], **fields)

    async def _detail(project_id: str) -> dict:
        st = app.state.watcher.state(project_id)
        if st and st.get("state") == "watching":
            await app.state.watcher.check_once(st)
        project = await gateway.get_project(project_id)
        tasks = await gateway.list_tasks(project_id)
        latest = tasks[0] if tasks else None
        tstatus = _presented_status(project_id, latest["status"] if latest else None)
        props = [verdicts.property_view(p, tstatus) for p in await gateway.properties(project_id)]
        try:
            qs = await gateway.questions(project_id)
        except GatewayError:
            qs = []
        counterexamples = [{"name": p.get("name"), "status": p["status"], "evidence": p.get("evidence"),
                            "why": p.get("why"), "source": p.get("source"), "artifacts": p.get("artifacts") or []}
                           for p in props if p["kind"] == "refuted"]
        artifacts = sorted({a for p in props for a in (p.get("artifacts") or [])})
        detail = {"project": project, "tasks": tasks, "latest_task": latest, "run": verdicts.task_view(tstatus),
                  "properties": props, "summary": verdicts.summarize(props, tstatus),
                  "counterexamples": counterexamples, "artifacts": artifacts,
                  "questions": [q for q in qs if q.get("state") == "PENDING"],
                  "all_questions": qs, "cap_watch": app.state.watcher.state(project_id),
                  "billing_stop": tstatus == "OUT_OF_BUDGET"}
        await _sync_record(project_id, detail)
        return detail

    @app.get("/api/projects/{project_id}")
    async def project_detail(project_id: str):
        return await _detail(_pid(project_id))

    @app.get("/api/projects/{project_id}/questions")
    async def project_questions(project_id: str):
        qs = await gateway.questions(_pid(project_id))
        return {"questions": [q for q in qs if q.get("state") == "PENDING"], "all": qs}

    @app.get("/api/projects/{project_id}/fix-prompt")
    async def fix_prompt(project_id: str, apply: bool = False):
        """Proposes follow-up prompt text only. Running it needs the continue prepare/confirm flow."""
        _pid(project_id)
        tasks = await gateway.list_tasks(project_id)
        res = sol_agent.RunResult(project_id, tasks[0]["status"] if tasks else "", "",
                                  await gateway.properties(project_id))
        return {"fix_prompt": sol_agent.fix_prompt(res, propose_only=not apply),
                "resume_prompt": sol_agent.resume_prompt(res), "refuted": [p.get("name") for p in res.refuted],
                "unresolved": [p.get("name") for p in res.unresolved], "note": "proposal only; nothing was sent"}

    @app.get("/api/projects/{project_id}/stream")
    async def stream(project_id: str, request: Request):
        _pid(project_id)

        async def gen():
            while True:
                if await request.is_disconnected():
                    return
                try:
                    d = await _detail(project_id)
                    payload = {"run": d["run"], "summary": d["summary"], "pending_questions": len(d["questions"]),
                               "cap_watch": d["cap_watch"], "latest_task": d["latest_task"]}
                    yield f"event: status\ndata: {json.dumps(payload)}\n\n"
                    if d["latest_task"] is None or d["latest_task"]["status"] in TERMINAL:
                        yield "event: done\ndata: {}\n\n"
                        return
                except PaymentRequired:
                    app.state.halted = {"at": time.time(), "reason": "402 while streaming"}
                    yield f"event: error\ndata: {json.dumps({'detail': '402 from Aristotle; stopped'})}\n\n"
                    return
                except Exception as e:  # noqa: BLE001
                    yield f"event: error\ndata: {json.dumps({'detail': redact.redact(str(e))})}\n\n"
                await asyncio.sleep(settings.stream_interval_seconds)

        return StreamingResponse(gen(), media_type="text/event-stream",
                                 headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

    @app.get("/api/runs/watchers")
    async def watchers():
        return {"watchers": app.state.watcher.all(), "audit": app.state.runs}

    @app.get("/api/runs/records")
    async def list_records(request: Request):
        recs = [r for r in app.state.records.list() if _visible_record(r, request)]
        return {"records": recs}

    @app.get("/api/runs/records/{record_id}")
    async def get_record(record_id: str, request: Request):
        rec = app.state.records.get(record_id)
        if rec is None or not _visible_record(rec, request):
            raise HTTPException(404, "record not found")
        return rec

    # ---- bundles (local only, nothing leaves the box)
    @app.post("/api/codegen")
    async def codegen_route(req: CodegenRequest):
        p = codegen.VaultParams(name=req.name, max_trade_lamports=req.max_trade_lamports,
                                max_daily_lamports=req.max_daily_lamports,
                                max_daily_loss_lamports=req.max_daily_loss_lamports, day_seconds=req.day_seconds,
                                extra_requirements=req.extra_requirements)
        bid = await asyncio.to_thread(app.state.bundles.from_codegen, p, req.run_cargo)
        return app.state.bundles.view(bid)

    @app.post("/api/bundles/upload")
    async def upload(files: list[UploadFile] = File(...), name: str = Form("upload")):
        data = []
        total = 0
        for f in files:
            b = await f.read()
            total += len(b)
            if total > settings.max_upload_bytes:
                raise BundleError("upload too large")
            data.append((f.filename or "file", b))
        bid = await asyncio.to_thread(app.state.bundles.from_upload, name, data, settings.max_upload_bytes,
                                      settings.max_upload_files)
        return app.state.bundles.view(bid)

    @app.get("/api/bundles/{bundle_id}")
    async def bundle(bundle_id: str):
        return app.state.bundles.view(bundle_id)

    @app.put("/api/bundles/{bundle_id}/spec")
    async def put_spec(bundle_id: str, body: TextUpdate):
        await asyncio.to_thread(app.state.bundles.write_text, bundle_id, "SPEC.md", body.text)
        return app.state.bundles.view(bundle_id)

    @app.put("/api/bundles/{bundle_id}/prompt")
    async def put_prompt(bundle_id: str, body: TextUpdate):
        await asyncio.to_thread(app.state.bundles.write_text, bundle_id, "PROMPT.txt", body.text)
        return app.state.bundles.view(bundle_id)

    @app.post("/api/bundles/{bundle_id}/scan")
    async def scan(bundle_id: str):
        return await asyncio.to_thread(app.state.bundles.rescan, bundle_id)

    # ---- our own prover first (free: no Aristotle, no credits)
    def _lean_holes_by_file(bid: str) -> dict[str, list[str]]:
        out = {}
        for rel in app.state.bundles.lean_files(bid):
            holes = lean_holes(app.state.bundles.read_text(bid, rel) or "")
            if holes:
                out[rel] = holes
        return out

    @app.get("/api/prover")
    async def prover_status():
        return app.state.prover.describe()

    @app.post("/api/bundles/{bundle_id}/prover-first")
    async def prover_first(bundle_id: str):
        """Run OUR prover on every Lean file with sorry. Verified proofs are written into the bundle; whatever it
        cannot close is recorded as the only thing Aristotle may be asked about. Never contacts Harmonic."""
        bundles = app.state.bundles
        files = _lean_holes_by_file(bundle_id)
        report_files, backend = [], app.state.prover.backend
        for rel, holes_before in files.items():
            src = bundles.read_text(bundle_id, rel) or ""
            try:
                res = await asyncio.to_thread(app.state.prover.prove, src, rel,
                                              "mathlib" if re.search(r"^\s*import\s+Mathlib", src, re.M) else "core",
                                              bundles.files_dir(bundle_id))
            except ProverError as e:
                raise HTTPException(e.status_code, redact.redact(str(e))) from None
            proved = res.get("proved_source")
            if proved and res.get("verified") and lean_holes(proved) != holes_before:
                bundles.write_lean(bundle_id, rel, proved)   # only what lean-prover's verifier accepted
            after = lean_holes(bundles.read_text(bundle_id, rel) or "")
            report_files.append({"file": rel, "holes_before": holes_before, "remaining": after,
                                 "closed": [h for h in holes_before if h not in after], "model": res.get("model"),
                                 "verdict": res.get("verdict")})
        bundles.rescan(bundle_id)
        report = {"content_hash": bundles.content_hash(bundle_id), "tried_at": time.time(), "backend": backend,
                  "files": report_files, "remaining": [{"file": f["file"], "lemma": h} for f in report_files for h in f["remaining"]],
                  "closed": [{"file": f["file"], "lemma": h} for f in report_files for h in f["closed"]]}
        bundles.set_prover_first(bundle_id, report)
        return report

    def _prover_gate(bid: str) -> dict | None:
        """Lean bundles: Aristotle is only for what our prover failed on. Returns the current report (or None for
        non-Lean bundles / when the gate is off)."""
        if not settings.require_prover_first or app.state.bundles.kind(bid) != "lean":
            return None
        rep = app.state.bundles.prover_first(bid)
        if not rep or rep.get("content_hash") != app.state.bundles.content_hash(bid):
            raise HTTPException(409, "submit blocked: run our own prover first (POST /api/bundles/{id}/prover-first); "
                                     "Aristotle is only used for lemmas it fails on, and the bundle changed since it last ran")
        if not rep["remaining"]:
            raise HTTPException(409, "submit blocked: nothing left for Aristotle; our prover closed every lemma that had a sorry")
        return rep

    # ---- billed actions: prepare -> human confirm -> execute with one-time token
    def _final_prompt(bid: str, prompt: str | None, scope: str) -> str:
        base = (prompt or app.state.bundles.read_text(bid, "PROMPT.txt")
                or codegen.default_prompt(app.state.bundles.meta(bid).get("name", "project"))).strip()
        text = f"{base}\n\n{SCOPES[scope]}"
        rep = _prover_gate(bid)
        if rep:
            lemmas = "\n".join(f"- {r['lemma']} ({r['file']})" for r in rep["remaining"])
            text += ("\n\nOur own prover already closed the other sorry holes and the verifier checked them. "
                     "Prove ONLY these remaining lemmas and do not change any theorem statement:\n" + lemmas)
        return text

    def _submit_payload(req: SubmitPayload) -> dict:
        return {"bundle_id": req.bundle_id, "bundle_hash": app.state.bundles.content_hash(req.bundle_id),
                "name": req.name, "prompt": _final_prompt(req.bundle_id, req.prompt, req.scope), "scope": req.scope,
                "cap_credits": float(req.cap_credits), "cancel_at_cap": req.cancel_at_cap,
                "questions": req.questions}

    async def _baseline(cancel_at_cap: bool) -> dict | None:
        try:
            return await gateway.balance()
        except PaymentRequired:
            raise
        except Exception as e:  # noqa: BLE001
            if cancel_at_cap:
                raise HTTPException(409, "cancel-at-cap needs a readable balance (an org-admin API key); "
                                         f"balance read failed: {redact.redact(str(e))}") from None
            return None

    def _ensure_clean(bid: str) -> None:
        ok, why = app.state.bundles.scan_is_current_and_clean(bid)
        if not ok:
            raise HTTPException(409, f"submit blocked: {why}")

    @app.post("/api/runs/submit/prepare")
    async def prepare_submit(req: SubmitPayload):
        _not_halted()
        _cap(req.cap_credits)
        _ensure_clean(req.bundle_id)
        bal = await _baseline(req.cancel_at_cap)
        payload = _submit_payload(req)
        token, ttl = app.state.confirm.issue("submit", payload)
        files = app.state.bundles.file_list(req.bundle_id)
        credits = bal["credits"] if bal else None
        return {"confirmation_token": token, "expires_in_seconds": ttl, "summary": {
            "action": "submit (new Aristotle project; uploads the files below to Harmonic)",
            "mode": gateway.mode, "project_name": req.name, "scope": req.scope, "scope_text": SCOPES[req.scope],
            "cap_credits": req.cap_credits, "cancel_at_cap": req.cancel_at_cap,
            "estimated_max_spend_credits": req.cap_credits if req.cancel_at_cap else None,
            "estimate_note": ("Upper bound: the watcher cancels at the cap, polling every "
                              f"{settings.cap_poll_seconds:g}s, so a small overshoot is possible."
                              if req.cancel_at_cap else "No cap: the run can spend until Aristotle stops it."),
            "balance_credits": credits,
            "balance_after_cap_credits": (credits - req.cap_credits) if credits is not None else None,
            "questions": req.questions, "prompt": payload["prompt"], "bundle_hash": payload["bundle_hash"],
            "files": files, "file_count": len(files), "kind": app.state.bundles.kind(req.bundle_id),
            "prover_first": (lambda r: {"backend": r["backend"], "closed": r["closed"], "remaining": r["remaining"]}
                             if r else None)(_prover_gate(req.bundle_id))}}

    @app.post("/api/runs/submit")
    async def submit(request: Request, req: SubmitRequest):
        _not_halted()
        _cap(req.cap_credits)
        payload = _submit_payload(req)
        app.state.confirm.consume(req.confirmation_token, "submit", payload)
        _ensure_clean(req.bundle_id)
        bal = await _baseline(req.cancel_at_cap)
        stage = app.state.settings.data_dir / "staging" / req.bundle_id
        await asyncio.to_thread(app.state.bundles.stage, req.bundle_id, stage)
        res = await gateway.submit(stage, payload["prompt"], req.name, req.questions)
        watch = None
        if bal is not None:
            watch = app.state.watcher.start(res["project_id"], res.get("task_id"), req.cap_credits,
                                            int(bal["small_credits"]), int(bal["small_credits_per_credit"]),
                                            req.cancel_at_cap)
        audit = {"t": time.time(), "action": "submit", "project_id": res["project_id"],
                 "cap_credits": req.cap_credits, "cancel_at_cap": req.cancel_at_cap}
        app.state.runs.append(audit)
        rec = app.state.records.create({
            **_actor(request),
            "action": "submit",
            "project_id": res["project_id"],
            "task_id": res.get("task_id"),
            "bundle_id": req.bundle_id,
            "name": req.name,
            "prompt": payload["prompt"],
            "scope": req.scope,
            "bundle_hash": payload["bundle_hash"],
            "cap_credits": req.cap_credits,
            "cancel_at_cap": req.cancel_at_cap,
            "questions_enabled": req.questions,
            "status": "IN_PROGRESS",
            "billing_stop": False,
            "intent": payload,
        })
        return {**res, "cap_watch": watch, "record_id": rec["record_id"]}

    def _continue_payload(req: ContinuePayload) -> dict:
        return {"project_id": req.project_id, "prompt": req.prompt.strip(), "cap_credits": float(req.cap_credits),
                "cancel_at_cap": req.cancel_at_cap, "questions": req.questions}

    @app.post("/api/runs/continue/prepare")
    async def prepare_continue(req: ContinuePayload):
        _not_halted()
        _pid(req.project_id)
        _cap(req.cap_credits)
        project = await gateway.get_project(req.project_id)
        bal = await _baseline(req.cancel_at_cap)
        payload = _continue_payload(req)
        token, ttl = app.state.confirm.issue("continue", payload)
        credits = bal["credits"] if bal else None
        return {"confirmation_token": token, "expires_in_seconds": ttl, "summary": {
            "action": "continue (starts a new billed task on an existing project)", "mode": gateway.mode,
            "project_id": req.project_id, "project_name": project.get("name"), "scope": "existing project files",
            "cap_credits": req.cap_credits, "cancel_at_cap": req.cancel_at_cap,
            "estimated_max_spend_credits": req.cap_credits if req.cancel_at_cap else None,
            "balance_credits": credits,
            "balance_after_cap_credits": (credits - req.cap_credits) if credits is not None else None,
            "questions": req.questions, "prompt": payload["prompt"]}}

    @app.post("/api/runs/continue")
    async def continue_run(request: Request, req: ContinueRequest):
        _not_halted()
        _pid(req.project_id)
        _cap(req.cap_credits)
        payload = _continue_payload(req)
        app.state.confirm.consume(req.confirmation_token, "continue", payload)
        bal = await _baseline(req.cancel_at_cap)
        res = await gateway.continue_project(req.project_id, payload["prompt"], req.questions)
        watch = None
        if bal is not None:
            watch = app.state.watcher.start(req.project_id, res.get("task_id"), req.cap_credits,
                                            int(bal["small_credits"]), int(bal["small_credits_per_credit"]),
                                            req.cancel_at_cap)
        app.state.runs.append({"t": time.time(), "action": "continue", "project_id": req.project_id,
                               "cap_credits": req.cap_credits, "cancel_at_cap": req.cancel_at_cap})
        rec = app.state.records.create({
            **_actor(request),
            "action": "continue",
            "project_id": req.project_id,
            "task_id": res.get("task_id"),
            "name": payload.get("prompt", "")[:80],
            "prompt": payload["prompt"],
            "cap_credits": req.cap_credits,
            "cancel_at_cap": req.cancel_at_cap,
            "questions_enabled": req.questions,
            "status": "IN_PROGRESS",
            "billing_stop": False,
            "intent": payload,
        })
        return {**res, "cap_watch": watch, "record_id": rec["record_id"]}

    @app.post("/api/projects/{project_id}/questions/{question_id}/answer")
    async def answer(project_id: str, question_id: str, body: AnswerRequest):
        """The only path that answers a question: text a human typed in the UI, sent verbatim."""
        _pid(project_id)
        _pid(question_id)
        return await gateway.answer_question(project_id, question_id, body.answer)

    @app.post("/api/projects/{project_id}/cancel")
    async def cancel(project_id: str):
        return await gateway.cancel(_pid(project_id))

    # ---- built frontend (docker / single-port mode)
    static = settings.static_dir
    if static and (static / "index.html").exists():
        @app.get("/{path:path}", include_in_schema=False)
        async def spa(path: str):
            if path.startswith("api/"):
                raise HTTPException(404)
            f = (static / path).resolve()
            if path and f.is_file() and static in f.parents:
                return FileResponse(f)
            return FileResponse(static / "index.html")

    return app
