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
from aristotle_solana import codegen, pricing, specdraft
from aristotle_solana.prover import ProverClient, ProverError, lean_holes, lean_statements

from . import __version__, recheck as recheck_mod, redact, spec as spec_mod, verdicts
from .auth import AuthError, authenticate, is_public_path
from .bundles import BundleError, BundleStore
from .capwatch import CapWatcher
from .config import Settings
from .confirm import ConfirmationError, ConfirmationStore
from .limits import RateLimiter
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
    # Per-property budgets: name -> credits (number) or {"credits": x, "acus": y}.
    # A property stopped by its budget is UNRESOLVED / no verdict, never a pass.
    property_budgets: dict | None = None


class PricingEstimateRequest(BaseModel):
    target_chain: str = "solana"
    target_type: str | None = None
    property_count: int = Field(10, ge=0, le=10_000)
    project_size: Literal["small", "medium", "large"] = "small"
    stages: list[str] | None = None
    property_names: list[str] | None = None
    prover_closed: int = Field(0, ge=0)


class DraftSpecRequest(BaseModel):
    target_chain: str | None = None


class TemplateBundleRequest(BaseModel):
    name: str | None = Field(None, max_length=80)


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

def create_app(settings: Settings | None = None, gateway=None, prover=None, clef=None) -> FastAPI:
    settings = settings or Settings.from_env()
    if gateway is None:
        gateway = LiveGateway() if settings.mode == "live" else MockGateway()
    if clef is None:
        # Clef is opt-in by key presence (GATEWAY_API_KEY / OPENROUTER_API_KEY);
        # with no key configured there is no Clef client and no Clef calls.
        from aristotle_solana.clef import ClefClient

        clef = ClefClient.from_env()
        if clef is not None:
            clef.model = settings.clef_model
    redact.install()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        yield
        await app.state.watcher.shutdown()

    app = FastAPI(title="Aristotle agent API", version=__version__, lifespan=lifespan,
                  docs_url="/api/docs", openapi_url="/api/openapi.json", redoc_url=None)
    app.state.settings = settings
    app.state.gw = gateway
    app.state.clef = clef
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

    app.state.bundle_limit = RateLimiter(settings.bundles_per_hour)
    app.state.prover_limit = RateLimiter(settings.prover_runs_per_hour)

    app.state.watcher = CapWatcher(gateway, settings.cap_poll_seconds, on_update=_on_watch_update)
    app.state.halted = None
    app.state.runs = []  # in-memory audit of billed actions (also persisted via records)
    if settings.runs_table:
        app.state.records = RunStore(table=settings.runs_table, region=settings.aws_region)
    else:
        app.state.records = RunStore(settings.data_dir / "runs.sqlite")

    # ---- who may touch what. Enforced here, on the path, so a new route is covered by default.
    def _operator(request: Request) -> bool:
        p = getattr(request.state, "principal", None)
        return p is not None and (p.kind == "service" or p.user_id in settings.operators)

    def _owns_bundle(request: Request, bid: str) -> bool:
        if _operator(request):
            return True
        try:
            return app.state.bundles.owner(bid) == request.state.principal.user_id
        except (BundleError, OSError, ValueError):
            return False

    def _project_access(request: Request, project_id: str) -> str | None:
        """'full', 'read' (a built-in mock sample) or None."""
        if _operator(request):
            return "full"
        recs = app.state.records.list_by_project(project_id)
        if any(r.get("dynamic_user_id") == request.state.principal.user_id for r in recs):
            return "full"
        return "read" if not recs and gateway.mode == "mock" else None

    def _denied(request: Request) -> tuple[int, str] | None:
        parts = request.scope["path"].strip("/").split("/")[1:]  # after "api"
        if len(parts) >= 2 and parts[0] == "bundles" and parts[1] != "upload":
            if not _owns_bundle(request, parts[1]):
                return 404, "bundle not found"
        if len(parts) >= 2 and parts[0] == "projects":
            access = _project_access(request, parts[1])
            if access is None:
                return 404, "project not found"
            if access == "read" and parts[-1] in {"answer", "cancel"}:
                return 403, "this is a shared sample project; it is read-only"
        spends = parts[:1] == ["runs"] or (parts[:1] == ["projects"] and parts[-1] in {"answer", "cancel"})
        if gateway.mode == "live" and spends and request.method != "GET" and not _operator(request):
            return 403, "only an operator can start or change a live Aristotle run (ARISTOTLE_OPERATORS)"
        return None

    def _own_bundle(request: Request, bid: str) -> None:
        if not _owns_bundle(request, bid):
            raise HTTPException(404, "bundle not found")

    def _own_project(request: Request, project_id: str) -> None:
        access = _project_access(request, project_id)
        if access != "full":
            raise HTTPException(403 if access else 404, "this is a shared sample project; it is read-only"
                                if access else "project not found")

    def _new_bundle_owner(request: Request) -> str:
        """The caller's id, after their limits are checked."""
        user = request.state.principal.user_id
        if not _operator(request):
            if not app.state.bundle_limit.allow(user):
                raise HTTPException(429, f"limit reached: {settings.bundles_per_hour} new bundles an hour")
            count, size = app.state.bundles.usage(user)
            if count >= settings.max_bundles_per_user or size >= settings.max_bundle_bytes_per_user:
                raise HTTPException(413, "your bundle storage is full; delete one (DELETE /api/bundles/{id}) and try again")
        return user

    @app.middleware("http")
    async def require_auth(request: Request, call_next):
        if is_public_path(request.url.path, request.method):
            return await call_next(request)
        try:
            # Off the event loop: the first sign-in after a restart fetches the signing keys.
            request.state.principal = await asyncio.to_thread(authenticate, request, settings)
        except AuthError as exc:
            return JSONResponse({"detail": exc.detail}, status_code=401)
        denied = await asyncio.to_thread(_denied, request)
        if denied:
            return JSONResponse({"detail": denied[1]}, status_code=denied[0])
        return await call_next(request)

    @app.middleware("http")
    async def limits_and_headers(request: Request, call_next):
        if request.method in {"POST", "PUT"}:
            length = request.headers.get("content-length", "")
            if not length.isdigit() and "transfer-encoding" in request.headers:
                return JSONResponse({"detail": "send a Content-Length"}, status_code=411)
            # Room for multipart headers on top of the files themselves.
            if length.isdigit() and int(length) > settings.max_upload_bytes + 2 * 1024 * 1024:
                return JSONResponse({"detail": "request too large"}, status_code=413)
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault("Content-Security-Policy", "frame-ancestors 'none'; base-uri 'self'; object-src 'none'")
        response.headers.setdefault("Strict-Transport-Security", "max-age=31536000")
        return response

    # CORS must be added last so it is the outermost middleware and 401s get ACAO headers.
    app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origins, allow_methods=["GET", "POST", "PUT", "DELETE"],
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
        if _operator(request):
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

    # ---- Son of Anton: spec-approval gate + per-property budgets (Phase 1)
    def _spec_gate(bid: str) -> dict:
        """Blocked (409) when a spec exists but is not approved/current.
        Bundles with no SPEC.md are not gated here (nothing to approve)."""
        st = app.state.bundles.spec_approval_status(bid)
        if st["spec_present"] and not st["approved"]:
            raise HTTPException(409, f"submit blocked: spec approval required — {st['reason']}. "
                                     f"Review SPEC.md and approve it (POST /api/bundles/{bid}/spec/approve) first.")
        return st

    def _norm_budgets(req: SubmitPayload, known_props: list[str]) -> dict | None:
        if not req.property_budgets:
            return None
        out = {}
        total_credits = 0.0
        for name, v in req.property_budgets.items():
            if known_props and name not in known_props:
                raise HTTPException(400, f"property_budgets: unknown property {name!r} "
                                           f"(spec properties: {', '.join(known_props)})")
            if isinstance(v, (int, float)):
                entry = {"credits": float(v), "acus": None}
            elif isinstance(v, dict):
                entry = {"credits": float(v["credits"]) if v.get("credits") is not None else None,
                         "acus": float(v["acus"]) if v.get("acus") is not None else None}
            else:
                raise HTTPException(400, f"property_budgets[{name!r}] must be a number or an object")
            if entry["credits"] is not None:
                if entry["credits"] <= 0:
                    raise HTTPException(400, f"property_budgets[{name!r}] must be positive")
                total_credits += entry["credits"]
            out[name] = entry
        if total_credits > float(req.cap_credits):
            raise HTTPException(400, f"property_budgets sum ({total_credits} credits) exceeds "
                                       f"cap_credits ({req.cap_credits})")
        return out

    # ---- read-only
    @app.get("/api/health")
    async def health():
        prover_desc = {}
        try:
            prover_desc = app.state.prover.describe() or {}
        except Exception:  # noqa: BLE001
            prover_desc = {}
        return {"ok": True, "agent": "Son of Anton", "version": __version__, "mode": gateway.mode,
                "prover_only": settings.prover_only, "harmonic_fallback": settings.allow_harmonic_fallback,
                "clef_model": settings.clef_model if app.state.clef is not None else None,
                "prover_surfaces": prover_desc.get("surfaces"),
                "api_key_configured": bool(gateway.key_configured()),
                "cargo": bool(shutil.which("cargo")), "gitleaks": bool(shutil.which("gitleaks")),
                "halted": app.state.halted, "default_cap_credits": settings.default_cap_credits,
                "max_cap_credits": settings.max_cap_credits, "cap_poll_seconds": settings.cap_poll_seconds,
                "scopes": {k: v for k, v in SCOPES.items()}}

    @app.get("/api/balance")
    async def balance(request: Request):
        if gateway.mode == "live" and not _operator(request):
            return {"status": "private", "credits": None, "small_credits": None, "next_expiry_at": None}
        return await gateway.balance()

    @app.get("/api/projects")
    async def projects(request: Request):
        items = await gateway.list_projects()
        items = [p for p in items if _project_access(request, p["project_id"])]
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
        mock = gateway.mode == "mock"
        raw = await gateway.properties(project_id)
        props = [verdicts.property_view(p, tstatus, mock) for p in raw]
        try:
            qs = await gateway.questions(project_id)
        except GatewayError:
            qs = []
        counterexamples = [{"name": p.get("name"), "status": p["status"], "evidence": p.get("evidence"),
                            "why": p.get("why"), "source": p.get("source"), "artifacts": p.get("artifacts") or []}
                           for p, r in zip(props, raw) if str(r.get("status")).upper() == "REFUTED"]
        artifacts = sorted({a for p in props for a in (p.get("artifacts") or [])})
        detail = {"project": project, "tasks": tasks, "latest_task": latest, "run": verdicts.task_view(tstatus),
                  "properties": props, "summary": verdicts.summarize(props, tstatus, mock), "simulated": mock,
                  "counterexamples": counterexamples, "artifacts": artifacts,
                  "questions": [q for q in qs if q.get("state") == "PENDING"],
                  "all_questions": qs, "cap_watch": app.state.watcher.state(project_id),
                  "recheck": (app.state.records.list_by_project(project_id) or [{}])[0].get("recheck"),
                  "billing_stop": tstatus == "OUT_OF_BUDGET"}
        await _sync_record(project_id, detail)
        return detail

    @app.get("/api/projects/{project_id}")
    async def project_detail(project_id: str):
        return await _detail(_pid(project_id))

    @app.post("/api/projects/{project_id}/reverify")
    async def reverify(project_id: str):
        """Phase 2: independent local Lean re-verification. Separate from the
        Harmonic verdict — confirms/flags PROVED properties only, never
        upgrades anything, and is stored on the run record."""
        _pid(project_id)
        sources: dict[str, str] = {}
        gw_sources = getattr(gateway, "artifact_sources", None)
        if gw_sources is not None:
            sources.update(await gw_sources(project_id))
        recs = app.state.records.list_by_project(project_id)
        if recs and recs[0].get("bundle_id"):
            bid = recs[0]["bundle_id"]
            try:
                for rel in app.state.bundles.lean_files(bid):
                    sources.setdefault(rel, app.state.bundles.read_text(bid, rel) or "")
            except Exception:  # noqa: BLE001 - a missing bundle must not hide the report
                pass
        props = [verdicts.property_view(p, None, gateway.mode == "mock") for p in await gateway.properties(project_id)]
        report = await asyncio.to_thread(recheck_mod.recheck_files, sources, props)
        report["project_id"] = project_id
        if recs:
            app.state.records.update(recs[0]["record_id"], recheck=report)
        return report

    # ---- report generation (a metered stage: report_generation ACUs)
    def _report_target(bundle_id: str | None) -> str:
        if bundle_id:
            try:
                return {"lean": "lean", "rust": "solana", "c": "rust", "verilog": "rust"}.get(
                    app.state.bundles.kind(bundle_id), "rust")
            except Exception:  # noqa: BLE001
                return "rust"
        return "rust"

    def _report_metering(target_type: str, n_props: int) -> dict:
        est = pricing.estimate(target_type, n_props, "small", stages=["report_generation"])
        return {"stage": "report_generation", "target_type": target_type, **est["stages"]["report_generation"],
                "acu_usd": pricing.ACU_USD, "settlement": pricing.SETTLEMENT}

    @app.post("/api/projects/{project_id}/report")
    async def project_report(project_id: str):
        """Assemble the downloadable verification report for a project: run
        record + property table (statuses exactly as returned) + recheck.
        Generation only — it changes no verdict and contacts no prover."""
        _pid(project_id)
        detail = await _detail(project_id)
        recs = app.state.records.list_by_project(project_id)
        rec = recs[0] if recs else {}
        props = detail["properties"]
        metering = _report_metering(_report_target(rec.get("bundle_id")), len(props))
        rc = detail.get("recheck") or {}
        simulated = detail["simulated"]
        lines = [f"# Anton — {'SIMULATED run, not a verification' if simulated else 'verification report'}", "",
                 *(["**Nothing in this report was verified.** This server runs in mock mode: the results below are "
                    "sample data, and no prover looked at your code.", ""] if simulated else []),
                 f"Project: {detail['project'].get('name') or project_id} (`{project_id}`)",
                 f"Generated: {time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())}",
                 f"Run status (as returned): {detail['run']['status']} — {detail['run']['label']}",
                 f"Overall: {detail['summary']['overall']}", "",
                 ("## Properties (simulated, none is a pass)" if simulated else "## Properties (only PROVED is a pass)"), "",
                 "| Property | Status | Evidence | Source |", "|---|---|---|---|"]
        for p in props:
            lines.append(f"| `{p.get('name')}` | {p.get('status')} | {p.get('evidence') or ''} | {p.get('source') or ''} |")
        if detail["counterexamples"]:
            lines += ["", "## Counterexamples & evidence", ""]
            for c in detail["counterexamples"]:
                lines.append(f"- `{c['name']}` {c['status']}: {c.get('why') or ''}")
        lines += ["", "## Independent re-verification (local Lean recheck)", "",
                  (f"Status: {rc.get('status')} — {rc.get('detail')}" if rc else
                   "Not run yet. Re-verify from the project page; a recheck can confirm or flag a "
                   "PROVED property, it never upgrades a non-PROVED one."), "",
                  "## Metering — report generation", "",
                  f"Report generation: {metering['acu_low']}–{metering['acu_high']} ACU "
                  f"(${metering['usd_low']}–${metering['usd_high']} at ${pricing.ACU_USD}/ACU). "
                  "Settlement: x402, USDC on Solana (SVM). ACU is a metering unit, not a token. "
                  "Metering is recorded only in this build; no funds move.", "",
                  "Verdict law: only PROVED is a pass. OUT_OF_BUDGET / COMPLETE_WITH_ERRORS runs "
                  "have no verdict; a property stopped by its budget is UNRESOLVED, never evidence of security."]
        out = {"project_id": project_id, "generated_at": time.time(), "markdown": "\n".join(lines) + "\n",
               "metering": metering, "summary": detail["summary"], "run": detail["run"], "simulated": simulated}
        if recs:
            app.state.records.update(recs[0]["record_id"], report=out)
        return out

    @app.post("/api/bundles/{bundle_id}/report")
    async def bundle_report(bundle_id: str):
        """Report for the own-prover lane (no Harmonic project needed):
        bundle + secret scan + spec approval + prover-first results + ACU
        estimate. This is the completable-without-Harmonic results view."""
        b = app.state.bundles
        view = b.view(bundle_id)
        approval = b.spec_approval_status(bundle_id)
        pf = b.prover_first(bundle_id) or {}
        target = _report_target(bundle_id)
        n_props = len(approval.get("properties") or [])
        metering = _report_metering(target, n_props)
        est = pricing.estimate(target, n_props, "small")
        closed = pf.get("closed") or []
        remaining = pf.get("remaining") or []
        closed_txt = ", ".join("`%s` (%s)" % (c["lemma"], c["file"]) for c in closed) or "none"
        remaining_txt = ", ".join("`%s` (%s)" % (r["lemma"], r["file"]) for r in remaining) or "none"
        lines = [f"# Anton — own-prover report", "",
                 f"Bundle: {view.get('name')} (`{bundle_id}`), kind {view.get('kind')}, "
                 f"{len(view.get('files') or [])} files, hash `{view.get('content_hash', '')[:16]}…`",
                 f"Generated: {time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())}", "",
                 "## Spec approval", "",
                 (f"Approved by {approval['approval']['approver']} (hash `{approval['spec_hash'][:16]}…`)"
                  if approval.get("approved") else f"NOT approved — {approval.get('reason')}"),
                 "", "Properties: " + (", ".join(f"`{p}`" for p in approval.get("properties") or []) or "none parsed"),
                 "", "## Secret scan", "",
                 (f"Clean ({', '.join((view.get('scan') or {}).get('engines') or [])})."
                  if (view.get("scan") or {}).get("clean") else "Not clean or not scanned — submit is blocked."),
                 "", "## Our prover first (DeepSeek-Prover-V2-7B + Lean kernel)", "",
                 (f"Backend: {pf.get('backend')}. Closed: {closed_txt}. Remaining: {remaining_txt}."
                  if pf else "Not run yet on this bundle. Run prover-first from the verify flow; "
                             "only proofs our own verifier accepted are ever written into the bundle."),
                 "", "## ACU estimate", "",
                 f"Total estimate ({target}, {n_props} properties, small): "
                 f"{est['total']['acu_low']}–{est['total']['acu_high']} ACU "
                 f"(${est['total']['usd_low']}–${est['total']['usd_high']}). "
                 f"Report generation: {metering['acu_low']}–{metering['acu_high']} ACU. "
                 "What our prover closes is not billed at the external proof-search rate; "
                 "the metered total is capped at the pre-approved estimate cap.", "",
                 "Verdict law: only PROVED is a pass; budget-stopped is UNRESOLVED, never evidence of security. "
                 "Settlement: x402, USDC on Solana (SVM); ACU is a metering unit, not a token; no funds move in this build."]
        out = {"bundle_id": bundle_id, "generated_at": time.time(), "markdown": "\n".join(lines) + "\n",
               "metering": metering, "estimate": est, "spec_approval": approval, "prover_first": pf or None}
        b.set_report(bundle_id, out)
        return out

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
    async def watchers(request: Request):
        def mine(rows):
            return [r for r in rows if _project_access(request, r["project_id"]) == "full"]
        return {"watchers": mine(app.state.watcher.all()), "audit": mine(app.state.runs)}

    @app.get("/api/runs/records")
    async def list_records(request: Request):
        user = None if _operator(request) else request.state.principal.user_id
        return {"records": app.state.records.list(user_id=user)}

    @app.get("/api/runs/records/{record_id}")
    async def get_record(record_id: str, request: Request):
        rec = app.state.records.get(record_id)
        if rec is None or not _visible_record(rec, request):
            raise HTTPException(404, "record not found")
        return rec

    # ---- bundles (local only, nothing leaves the box)
    @app.post("/api/codegen")
    async def codegen_route(req: CodegenRequest, request: Request):
        owner = _new_bundle_owner(request)
        p = codegen.VaultParams(name=req.name, max_trade_lamports=req.max_trade_lamports,
                                max_daily_lamports=req.max_daily_lamports,
                                max_daily_loss_lamports=req.max_daily_loss_lamports, day_seconds=req.day_seconds,
                                extra_requirements=req.extra_requirements)
        bid = await asyncio.to_thread(app.state.bundles.from_codegen, p, req.run_cargo, owner)
        return app.state.bundles.view(bid)

    @app.post("/api/bundles/upload")
    async def upload(request: Request, files: list[UploadFile] = File(...), name: str = Form("upload")):
        owner = _new_bundle_owner(request)
        data = []
        total = 0
        for f in files:
            b = await f.read()
            total += len(b)
            if total > settings.max_upload_bytes:
                raise BundleError("upload too large")
            data.append((f.filename or "file", b))
        bid = await asyncio.to_thread(app.state.bundles.from_upload, name, data, settings.max_upload_bytes,
                                      settings.max_upload_files, owner)
        return app.state.bundles.view(bid)

    @app.get("/api/bundles/{bundle_id}")
    async def bundle(bundle_id: str):
        return app.state.bundles.view(bundle_id)

    @app.delete("/api/bundles/{bundle_id}")
    async def delete_bundle(bundle_id: str):
        await asyncio.to_thread(app.state.bundles.delete, bundle_id)
        return {"deleted": bundle_id}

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

    # ---- Son of Anton: spec approval, draft specs, pricing (ACU / SVM settlement)
    @app.get("/api/bundles/{bundle_id}/spec-approval")
    async def spec_approval(bundle_id: str):
        return app.state.bundles.spec_approval_status(bundle_id)

    @app.post("/api/bundles/{bundle_id}/spec/approve")
    async def approve_spec(bundle_id: str, request: Request):
        actor = _actor(request)
        return await asyncio.to_thread(app.state.bundles.approve_spec, bundle_id,
                                       actor.get("dynamic_user_id") or "operator")

    @app.post("/api/bundles/{bundle_id}/draft-spec")
    async def draft_spec(bundle_id: str, body: DraftSpecRequest | None = None):
        """Deterministic template draft. Writes SPEC.md as a DRAFT — never
        approved; the approval gate above is still required before submit."""
        b = app.state.bundles
        files = [f["path"] for f in b.file_list(bundle_id)]
        draft = specdraft.draft_spec(b.meta(bundle_id).get("name", "project"), b.kind(bundle_id),
                                     files, (body.target_chain if body else None))
        await asyncio.to_thread(b.write_text, bundle_id, "SPEC.md", draft["spec"])
        return {**draft, "spec_approval": b.spec_approval_status(bundle_id)}

    @app.get("/api/pricing")
    async def pricing_info():
        return {"agent": "Son of Anton", "acu_usd": pricing.ACU_USD, "stages": list(pricing.STAGES),
                "targets": list(pricing.CHAINS), "settlement": pricing.SETTLEMENT,
                "anchors": {"spec_drafting_small_project_acu": [25, 50],
                            "erc20_10_properties_proof_search_acu": [500, 1000]},
                "templates": {k: {"name": v["name"], "properties": [p["name"] for p in v["properties"]]}
                              for k, v in pricing.TEMPLATES.items()},
                "rule": pricing.prover_first_savings(pricing.estimate(), 0)["rule"]}

    @app.get("/api/templates/{target}")
    async def template(target: str):
        t = pricing.TEMPLATES.get(target.lower())
        if not t:
            raise HTTPException(404, f"no template for target {target!r}; targets: {sorted(pricing.TEMPLATES)}")
        return {"target": target.lower(), **t}

    @app.post("/api/templates/{target}/bundle")
    async def template_bundle(target: str, request: Request, body: TemplateBundleRequest | None = None):
        """Create a spec-first starter bundle from a target template.

        The bundle carries the template's DRAFT spec (never approved — the
        spec-approval gate still applies), a default prompt, and a TARGET.md
        stating plainly that no target source code is in the bundle yet:
        real source arrives via upload or codegen, and this starter exists so
        the spec → approve → estimate → prover flow can start immediately.
        Local only; nothing leaves the box."""
        tgt = target.lower()
        t = pricing.TEMPLATES.get(tgt)
        if not t:
            raise HTTPException(404, f"no template for target {target!r}; targets: {sorted(pricing.TEMPLATES)}")
        owner = _new_bundle_owner(request)
        name = (body.name if body and body.name else t["name"]).strip() or t["name"]
        files_list = ["SPEC.md", "PROMPT.txt", "TARGET.md"]
        draft = specdraft.draft_spec(name, "unknown", files_list, tgt)
        target_md = (f"# Target: {tgt} — template {t['name']}\n\n"
                     "This is a spec-first starter bundle created by Son of Anton. It contains a DRAFT\n"
                     "spec only — NO target source code is included yet. Add the real program/contract\n"
                     "source by uploading it as a new bundle (or generate the risk_vault crate), then\n"
                     "re-draft or edit SPEC.md, approve the spec, and run the estimate/prover steps.\n"
                     f"Template properties: {', '.join(p['name'] for p in t['properties'])}\n")
        data = [("SPEC.md", draft["spec"].encode()), ("PROMPT.txt", codegen.default_prompt(name).encode()),
                ("TARGET.md", target_md.encode())]
        bid = await asyncio.to_thread(app.state.bundles.from_upload, name, data,
                                      settings.max_upload_bytes, settings.max_upload_files, owner)
        view = app.state.bundles.view(bid)
        return {**view, "template_target": tgt, "template": t["name"],
                "preset_note": "spec-first starter: no target source code in this bundle yet"}

    # ---- preset: verify the Son of Anton program (assessment 2026-12-05)
    _preset_dir = Path(__file__).parent / "presets" / "son_of_anton"

    def _preset_meta() -> dict:
        spec_text = (_preset_dir / "SPEC.md").read_text() if (_preset_dir / "SPEC.md").exists() else ""
        return {
            "id": "son-of-anton",
            "name": "Verify the Son of Anton program",
            "assessment": "verify with conditions",
            "assessment_label": "assessment: verify with conditions — not production-ready",
            "target": {"repo": "Solizardking/son_of_anton_program", "commit": "6739080",
                       "file": "programs/son_of_anton_program/src/lib.rs", "lines": 219,
                       "framework": "Anchor 0.30.1", "instructions": 6, "state": "Vault PDA"},
            "headline": [
                "execute_trade currently moves NO funds — the DEX CPI is a comment/stub; "
                "tracked balance and real lamports diverge after the first trade, and lamports leave only via purge.",
                "Program-ID discrepancy UNRESOLVED: source/README 2eAYPYKbawLyNjEBiuzmXCsiAmKggKvyVLdTf98xubjf "
                "vs Anchor.toml mainnet Dykb6tCkmTgZvJphjVMGnc3NnD24KWGxPP5sB3xu8rK2. Deployment/value-at-risk not checked on-chain.",
                "Authority is root by design (manages agents; purge drains everything to authority) — a trust assumption, not a property.",
            ],
            "properties": spec_mod.parse_spec_properties(spec_text),
            "excluded_properties": [
                {"id": "P5", "name": "authority impotence", "why": "crossed out in the assessment: false by design — authority can purge and drain everything"},
                {"id": "P10", "name": "fee accounting bounds", "why": "crossed out in the assessment: the program charges no fees; nothing to bound"},
            ],
            "estimate_acu": {"low": 400, "high": 900, "usd_low": 80, "usd_high": 180,
                             "note": "labelled estimate from the assessment, not a quote; Harmonic credit burn is separate and uncalibrated"},
            "source_included": (_preset_dir / "lib.rs").exists(),
        }

    @app.get("/api/presets/son-of-anton")
    async def preset_son_of_anton():
        return _preset_meta()

    @app.post("/api/presets/son-of-anton/bundle")
    async def preset_son_of_anton_bundle(request: Request):
        """Create the preset bundle: the real lib.rs @6739080 (fetched via the
        GitHub MCP — the clone never landed in the egress stall), the
        assessment's SPEC.md (DRAFT for approval purposes — the gate still
        applies), PRESET.md with the findings, and a default prompt.
        Local only; nothing is submitted anywhere."""
        if not (_preset_dir / "lib.rs").exists():
            raise HTTPException(503, "preset source lib.rs is not present in this deployment; "
                                     "the property list is available from GET /api/presets/son-of-anton")
        owner = _new_bundle_owner(request)
        name = "son-of-anton-program"
        data = [("programs/son_of_anton_program/src/lib.rs", (_preset_dir / "lib.rs").read_bytes()),
                ("SPEC.md", (_preset_dir / "SPEC.md").read_bytes()),
                ("PRESET.md", (_preset_dir / "PRESET.md").read_bytes()),
                ("PROMPT.txt", codegen.default_prompt(name).encode())]
        bid = await asyncio.to_thread(app.state.bundles.from_upload, name, data,
                                      settings.max_upload_bytes, settings.max_upload_files, owner)
        view = app.state.bundles.view(bid)
        return {**view, "preset": _preset_meta()}

    @app.post("/api/pricing/estimate")
    async def pricing_estimate(req: PricingEstimateRequest):
        try:
            est = pricing.estimate(req.target_chain, req.property_count, req.project_size,
                                   req.stages, target_type=req.target_type)
        except ValueError as e:
            raise HTTPException(400, str(e)) from None
        out = {"estimate": est}
        if req.property_names:
            out["per_property_budgets"] = pricing.per_property_budgets(est, req.property_names)
        if req.prover_closed:
            out["prover_first_savings"] = pricing.prover_first_savings(
                est, req.prover_closed, req.project_size, target_type=est["target_type"])
        return out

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
    async def prover_first(bundle_id: str, request: Request):
        """Run OUR prover on every Lean file with sorry. Verified proofs are written into the bundle; whatever it
        cannot close is recorded as the only thing Aristotle may be asked about. Never contacts Harmonic."""
        bundles = app.state.bundles
        files = _lean_holes_by_file(bundle_id)
        if len(files) > settings.max_prover_files:
            raise HTTPException(413, f"{len(files)} Lean files have open proofs; the limit is {settings.max_prover_files} at a time")
        if files and not _operator(request) and not app.state.prover_limit.allow(request.state.principal.user_id):
            raise HTTPException(429, f"limit reached: {settings.prover_runs_per_hour} prover runs an hour")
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
            changed = bool(proved) and not set(lean_statements(src)) <= set(lean_statements(proved))
            if proved and res.get("verified") and not changed and lean_holes(proved) != holes_before:
                bundles.write_lean(bundle_id, rel, proved)   # only what lean-prover's verifier accepted
            after = lean_holes(bundles.read_text(bundle_id, rel) or "")
            report_files.append({"file": rel, "holes_before": holes_before, "remaining": after,
                                 "closed": [h for h in holes_before if h not in after], "model": res.get("model"),
                                 "verdict": ("refused: the prover changed a theorem statement" if changed
                                             else res.get("verdict"))})
        bundles.rescan(bundle_id)
        report = {"content_hash": bundles.content_hash(bundle_id), "tried_at": time.time(), "backend": backend,
                  "files": report_files, "remaining": [{"file": f["file"], "lemma": h} for f in report_files for h in f["remaining"]],
                  "closed": [{"file": f["file"], "lemma": h} for f in report_files for h in f["closed"]]}
        if report["remaining"] and app.state.clef is not None:
            # Clef System One triage at the real decision point: lemmas remain,
            # so what next? ADVISORY ONLY — recorded in the report; the
            # prover-only gate below never consults it.
            try:
                report["clef_advice"] = await asyncio.to_thread(
                    app.state.clef.triage_remaining, closed=len(report["closed"]),
                    remaining=report["remaining"], prover_only=settings.prover_only)
            except Exception as e:  # noqa: BLE001 — advisory; never break the prover run
                report["clef_advice"] = {"error": f"{type(e).__name__}: {e}"[:200]}
        bundles.set_prover_first(bundle_id, report)
        return report

    def _harmonic_allowed() -> bool:
        """Harmonic/aristotlelib submission is reachable ONLY when the dev has
        explicitly opted in twice: prover-only off AND the fallback on. Mock
        mode is not Harmonic at all, so it is never gated here."""
        if gateway.mode != "live":
            return True
        return (not settings.prover_only) and settings.allow_harmonic_fallback

    def _prover_only_block(what: str) -> HTTPException:
        return HTTPException(409, f"submit blocked: prover-only mode — {what} cannot be verified by our own "
                                  "prover, and Harmonic fallback is disabled. To allow Harmonic, set "
                                  "ARISTOTLE_PROVER_ONLY=false AND ARISTOTLE_ALLOW_HARMONIC_FALLBACK=true.")

    def _prover_gate(bid: str) -> dict | None:
        """Lean bundles: Aristotle is only for what our prover failed on. Returns the current report (or None for
        non-Lean bundles / when the gate is off).

        Prover-only (default): in live mode, anything our prover has not
        verified FAILS CLOSED here instead of reaching aristotlelib/Harmonic —
        for non-Lean bundles too, since our prover cannot verify them at all."""
        if not _harmonic_allowed():
            if app.state.bundles.kind(bid) != "lean":
                raise _prover_only_block(f"bundle kind {app.state.bundles.kind(bid)!r} (our prover verifies Lean only)")
            rep0 = app.state.bundles.prover_first(bid)
            if rep0 and rep0.get("content_hash") == app.state.bundles.content_hash(bid) and not rep0["remaining"]:
                raise HTTPException(409, "submit blocked: nothing left to submit; our prover closed every lemma that had a sorry")
            if rep0 and rep0.get("content_hash") == app.state.bundles.content_hash(bid):
                raise _prover_only_block(f"our prover could not verify {len(rep0['remaining'])} lemma(s) "
                                         f"({', '.join(r['lemma'] for r in rep0['remaining'])})")
            raise HTTPException(409, "submit blocked: run our own prover first (POST /api/bundles/{id}/prover-first); "
                                     "prover-only mode submits nothing to Harmonic")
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

    def _pricing_block(bid: str, props: list[str]) -> tuple[dict, dict]:
        kind = app.state.bundles.kind(bid)
        target = specdraft.TARGET_FOR_KIND.get(kind, "rust")
        est = pricing.estimate(target, len(props) or 1, "small")
        rep = app.state.bundles.prover_first(bid) if kind == "lean" else None
        closed = len(rep["closed"]) if rep else 0
        savings = pricing.prover_first_savings(est, closed, "small", target_type=target)
        return est, savings

    def _submit_payload(req: SubmitPayload) -> dict:
        st = _spec_gate(req.bundle_id)
        budgets = _norm_budgets(req, st["properties"])
        est, savings = _pricing_block(req.bundle_id, st["properties"])
        return {"bundle_id": req.bundle_id, "bundle_hash": app.state.bundles.content_hash(req.bundle_id),
                "name": req.name, "prompt": _final_prompt(req.bundle_id, req.prompt, req.scope), "scope": req.scope,
                "cap_credits": float(req.cap_credits), "cancel_at_cap": req.cancel_at_cap,
                "questions": req.questions,
                "spec_approval": ({"spec_hash": st["spec_hash"], "approved_at": st["approval"]["approved_at"],
                                   "approver": st["approval"]["approver"], "properties": st["properties"]}
                                  if st["approved"] else None),
                "property_budgets": budgets,
                "pricing_estimate": est, "prover_first_savings": savings}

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
    async def prepare_submit(req: SubmitPayload, request: Request):
        _own_bundle(request, req.bundle_id)
        _not_halted()
        _cap(req.cap_credits)
        _ensure_clean(req.bundle_id)
        bal = await _baseline(req.cancel_at_cap)
        payload = _submit_payload(req)
        token, ttl = app.state.confirm.issue("submit", {**payload, "user": request.state.principal.user_id})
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
            "spec_approval": payload["spec_approval"], "property_budgets": payload["property_budgets"],
            "pricing_estimate": payload["pricing_estimate"],
            "prover_first_savings": payload["prover_first_savings"],
            "files": files, "file_count": len(files), "kind": app.state.bundles.kind(req.bundle_id),
            "prover_first": (lambda r: {"backend": r["backend"], "closed": r["closed"], "remaining": r["remaining"]}
                             if r else None)(_prover_gate(req.bundle_id))}}

    @app.post("/api/runs/submit")
    async def submit(request: Request, req: SubmitRequest):
        _own_bundle(request, req.bundle_id)
        _not_halted()
        _cap(req.cap_credits)
        payload = _submit_payload(req)
        app.state.confirm.consume(req.confirmation_token, "submit", {**payload, "user": request.state.principal.user_id})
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
            "spec_approval": payload["spec_approval"],
            "property_budgets": payload["property_budgets"],
            "pricing_estimate": payload["pricing_estimate"],
            "status": "IN_PROGRESS",
            "billing_stop": False,
            "intent": payload,
        })
        return {**res, "cap_watch": watch, "record_id": rec["record_id"]}

    def _continue_payload(req: ContinuePayload) -> dict:
        return {"project_id": req.project_id, "prompt": req.prompt.strip(), "cap_credits": float(req.cap_credits),
                "cancel_at_cap": req.cancel_at_cap, "questions": req.questions}

    @app.post("/api/runs/continue/prepare")
    async def prepare_continue(req: ContinuePayload, request: Request):
        _pid(req.project_id)
        _own_project(request, req.project_id)
        _not_halted()
        _cap(req.cap_credits)
        if not _harmonic_allowed():
            raise _prover_only_block("continuing an existing Harmonic project")
        project = await gateway.get_project(req.project_id)
        bal = await _baseline(req.cancel_at_cap)
        payload = _continue_payload(req)
        token, ttl = app.state.confirm.issue("continue", {**payload, "user": request.state.principal.user_id})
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
        _pid(req.project_id)
        _own_project(request, req.project_id)
        _not_halted()
        _cap(req.cap_credits)
        if not _harmonic_allowed():
            raise _prover_only_block("continuing an existing Harmonic project")
        payload = _continue_payload(req)
        app.state.confirm.consume(req.confirmation_token, "continue", {**payload, "user": request.state.principal.user_id})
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
