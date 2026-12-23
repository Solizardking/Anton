"""The web API. Every route is under /api. See README.md, "What keeps it safe"."""

from __future__ import annotations

import asyncio
import json
import re
import shutil
import time
from contextlib import asynccontextmanager
from typing import Literal

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from pydantic import BaseModel, Field, field_validator

from anton import __version__, codegen, evidence, leandraft, llm, pricing, specdraft
from anton.clef import ClefClient
from anton.prover import ProverClient
from anton.verdicts import ACTIVE, run_view

from . import presets, redact, report
from .auth import AuthError, authenticate, is_public_path
from .bundles import BundleError, BundleStore
from .config import Settings
from .limits import RateLimiter
from .records import RunStore
from .runner import Runner

U64_MAX = 2**64 - 1
Target = Literal["solana", "evm", "rust", "lean"]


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
        out = [" ".join(r.split()) for r in v if r.strip()]
        if any(len(r) > 2000 for r in out):
            raise ValueError("each rule must be under 2000 characters")
        return out


class SpecText(BaseModel):
    text: str = Field(max_length=200_000)


class LeanText(BaseModel):
    path: str = Field(min_length=6, max_length=200)
    text: str = Field(max_length=250_000)


class Approve(BaseModel):
    # The hash the person was looking at. Approving something that changed in the meantime is refused.
    hash: str | None = Field(None, max_length=64)


class DraftSpec(BaseModel):
    target: Target | None = None


class DraftLean(BaseModel):
    replace: bool = False


class TemplateBundle(BaseModel):
    name: str | None = Field(None, max_length=80)


class EstimateRequest(BaseModel):
    target: Target = "solana"
    property_count: int = Field(10, ge=0, le=10_000)
    project_size: Literal["small", "medium", "large"] = "small"
    already_proved: int = Field(0, ge=0, le=10_000)


def create_app(settings: Settings | None = None, prover: ProverClient | None = None, clef=None, complete=None) -> FastAPI:
    """`prover`, `clef` and `complete` (the model call used for drafts) are replaceable for tests."""
    settings = settings or Settings.from_env()
    redact.install()
    prover = prover or ProverClient()
    bundles, runs = BundleStore(settings.data_dir), RunStore(settings.data_dir / "runs.sqlite")
    runner = Runner(runs, bundles, prover, clef if clef is not None else ClefClient.from_env(), complete)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        runner.start()
        yield
        await asyncio.to_thread(runner.close)

    app = FastAPI(title="Anton API", version=__version__, lifespan=lifespan, docs_url="/api/docs",
                  openapi_url="/api/openapi.json", redoc_url=None)
    app.state.settings, app.state.runner, app.state.bundles, app.state.runs = settings, runner, bundles, runs
    app.state.bundle_limit, app.state.run_limit = RateLimiter(settings.bundles_per_hour), RateLimiter(settings.runs_per_hour)

    # ---- who may touch what. Enforced here, on the path, so a new route is covered by default.
    def _operator(request: Request) -> bool:
        p = request.state.principal
        return p.kind == "service" or p.user_id in settings.operators

    def _user(request: Request) -> str:
        return request.state.principal.user_id

    def _denied(request: Request) -> str | None:
        parts = request.scope["path"].strip("/").split("/")[1:]  # after "api"
        if len(parts) < 2 or _operator(request):
            return None
        if parts[0] == "bundles" and parts[1] != "upload":
            try:
                owner = bundles.owner(parts[1])
            except (BundleError, OSError, ValueError):
                owner = None
            return None if owner == _user(request) else "project not found"
        if parts[0] == "runs":
            run = runs.get(parts[1])
            return None if run and run["owner"] == _user(request) else "run not found"
        return None

    def _new_bundle_owner(request: Request) -> str:
        user = _user(request)
        if not _operator(request):
            if not app.state.bundle_limit.allow(user):
                raise HTTPException(429, f"You can create {settings.bundles_per_hour} projects an hour. Try again later.")
            count, size = bundles.usage(user)
            if count >= settings.max_bundles_per_user or size >= settings.max_bundle_bytes_per_user:
                raise HTTPException(413, "Your storage is full. Delete a project and try again.")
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
            return JSONResponse({"detail": denied}, status_code=404)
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

    @app.exception_handler(BundleError)
    async def _bundle_error(request: Request, exc: BundleError):
        return JSONResponse({"detail": redact.redact(str(exc))}, status_code=exc.status_code)

    # ---- about this server
    @app.get("/api/health")
    async def health():
        return {"ok": True, "agent": "Anton", "version": __version__}

    @app.get("/api/setup")
    async def setup():
        """What this server can do right now, for the dashboard."""
        return {"prover": await asyncio.to_thread(prover.status), "drafting": bool(complete or llm.select_providers()),
                "cargo": bool(shutil.which("cargo")), "gitleaks": bool(shutil.which("gitleaks")),
                "limits": {"runs_per_hour": settings.runs_per_hour, "bundles_per_hour": settings.bundles_per_hour,
                           "lean_files": settings.max_lean_files, "upload_bytes": settings.max_upload_bytes}}

    # ---- projects
    async def _create(request: Request, name: str, files: list[tuple[str, bytes]]) -> dict:
        owner = _new_bundle_owner(request)
        bid = await asyncio.to_thread(bundles.from_upload, name, files, settings.max_upload_bytes, settings.max_upload_files, owner)
        return bundles.view(bid)

    @app.get("/api/bundles")
    async def list_bundles(request: Request):
        return {"bundles": await asyncio.to_thread(bundles.list, _user(request))}

    @app.post("/api/codegen")
    async def codegen_route(req: CodegenRequest, request: Request):
        params = codegen.VaultParams(req.name, req.max_trade_lamports, req.max_daily_lamports, req.max_daily_loss_lamports,
                                     req.day_seconds, req.extra_requirements)
        bid = await asyncio.to_thread(bundles.from_codegen, params, req.run_cargo, _new_bundle_owner(request))
        return bundles.view(bid)

    @app.post("/api/bundles/upload")
    async def upload(request: Request, files: list[UploadFile] = File(...), name: str = Form("upload")):
        data, total = [], 0
        for f in files:
            b = await f.read()
            total += len(b)
            if total > settings.max_upload_bytes:
                raise BundleError("upload too large", 413)
            data.append((f.filename or "file", b))
        return await _create(request, name, data)

    @app.get("/api/presets/son-of-anton")
    async def preset():
        return presets.son_of_anton()

    @app.post("/api/presets/son-of-anton/bundle")
    async def preset_bundle(request: Request):
        return await _create(request, "son-of-anton-program", presets.son_of_anton_files())

    @app.get("/api/presets/crust")
    async def crust_examples():
        return presets.crust()

    @app.post("/api/presets/crust/{example}/bundle")
    async def crust_bundle(example: str, request: Request):
        files = presets.crust_files(example)
        if files is None:
            raise HTTPException(404, "there is no such Crust example")
        return await _create(request, example, files)

    @app.post("/api/templates/{target}/bundle")
    async def template_bundle(target: Target, request: Request, body: TemplateBundle | None = None):
        """A project with a draft SPEC.md and nothing else yet."""
        name = ((body and body.name) or pricing.TEMPLATES[target]["name"]).strip() or target
        draft = specdraft.draft_spec(name, target, [], target)
        return await _create(request, name, [("SPEC.md", draft["spec"].encode())])

    @app.get("/api/bundles/{bundle_id}")
    async def bundle(bundle_id: str):
        return bundles.view(bundle_id)

    @app.get("/api/bundles/{bundle_id}/evidence")
    async def project_evidence(bundle_id: str):
        """What is known about the compiled program and about the Lean model. Two separate facts, so there is no overall verdict."""
        def model() -> dict:
            done, now = runs.list(bundle_id=bundle_id), bundles.lean_sources(bundle_id)
            done = [r for r in done if r["kind"] == "prove"]
            for run in sorted(done, key=lambda r: r["status"] != "COMPLETE"):  # the newest complete run first
                rows = evidence.of_project(run, runs.proofs(run["id"]), now)
                if rows is not None:
                    if not rows:
                        return {"rows": [], "run_id": None, "at": None, "missing": "The Lean files state no theorem."}
                    return {"rows": rows, "run_id": run["id"], "at": run.get("finished_at"), "missing": None}
            why = ("There is no Lean model in this project." if not now else "Anton has not checked this model yet." if not done
                   else "The Lean files changed after the last run, so its result does not count for them.")
            return {"rows": [], "run_id": None, "at": None, "missing": why}
        programs = [{"path": p["path"], "check": presets.crust_check(p["sha256"])} for p in bundles.crust(bundle_id)]
        return {"programs": programs, "model": await asyncio.to_thread(model)}

    @app.delete("/api/bundles/{bundle_id}")
    async def delete_bundle(bundle_id: str):
        await asyncio.to_thread(bundles.delete, bundle_id)
        return {"deleted": bundle_id}

    @app.get("/api/bundles/{bundle_id}/file")
    async def read_file(bundle_id: str, path: str):
        text = bundles.read_text(bundle_id, path)
        if text is None:
            raise HTTPException(404, "no such file in this project")
        return {"path": path, "text": text}

    @app.put("/api/bundles/{bundle_id}/spec")
    async def put_spec(bundle_id: str, body: SpecText):
        await asyncio.to_thread(bundles.write_spec, bundle_id, body.text)
        return bundles.view(bundle_id)

    @app.put("/api/bundles/{bundle_id}/lean")
    async def put_lean(bundle_id: str, body: LeanText):
        await asyncio.to_thread(bundles.write_lean, bundle_id, body.path, body.text)
        return bundles.view(bundle_id)

    @app.post("/api/bundles/{bundle_id}/scan")
    async def scan(bundle_id: str):
        await asyncio.to_thread(bundles.rescan, bundle_id)
        return bundles.view(bundle_id)

    @app.post("/api/bundles/{bundle_id}/draft-spec")
    async def draft_spec(bundle_id: str, body: DraftSpec | None = None):
        """Replaces SPEC.md with a template draft. It is not approved."""
        files = [f["path"] for f in bundles.file_list(bundle_id) if f["path"] != "SPEC.md"]
        draft = specdraft.draft_spec(bundles.meta(bundle_id).get("name", "project"), bundles.kind(bundle_id), files, body.target if body else None)
        await asyncio.to_thread(bundles.write_spec, bundle_id, draft["spec"])
        return bundles.view(bundle_id)

    @app.post("/api/bundles/{bundle_id}/approve")
    async def approve(bundle_id: str, request: Request, body: Approve | None = None):
        if body and body.hash and body.hash != bundles.approval(bundle_id)["hash"]:
            raise HTTPException(409, "The project changed since you opened it. Read it again before you approve it.")
        await asyncio.to_thread(bundles.approve, bundle_id, _user(request))
        return bundles.view(bundle_id)

    # ---- runs
    def _start(request: Request, bid: str, kind: str, approval: dict) -> dict:
        ok, why = bundles.scan_is_current_and_clean(bid)
        if not ok:
            raise HTTPException(409, f"Nothing was sent: {why}.")
        if runs.list(bundle_id=bid, statuses=ACTIVE, limit=1):
            raise HTTPException(409, "This project already has a run in progress.")
        if not _operator(request) and not app.state.run_limit.allow(_user(request)):
            raise HTTPException(429, f"You can start {settings.runs_per_hour} runs an hour. Try again later.")
        return _view(runner.submit(kind, _user(request), bid, name=bundles.meta(bid).get("name", "project"), project_kind=bundles.kind(bid),
                                   rules=approval["rules"], approved_by=approval["by"], approved_at=approval["at"]))

    @app.post("/api/bundles/{bundle_id}/runs", status_code=202)
    async def start_run(bundle_id: str, request: Request):
        """Prove what is open and check everything. Needs Lean, a clean scan and, when there is a SPEC.md, an approval."""
        lean_files, approval = bundles.lean_files(bundle_id), bundles.approval(bundle_id)
        if not lean_files:
            raise HTTPException(409, "There is no Lean in this project yet, so there is nothing to prove. Draft a Lean model first, or add one.")
        if len(lean_files) > settings.max_lean_files:
            raise HTTPException(413, f"This project has {len(lean_files)} Lean files. The limit is {settings.max_lean_files}.")
        if approval["spec_present"] and not approval["approved"]:
            raise HTTPException(409, f"Not started: {approval['reason']}.")
        if not prover.ready:
            raise HTTPException(503, "The prover is not set up on this server yet.")
        return _start(request, bundle_id, "prove", approval)

    @app.post("/api/bundles/{bundle_id}/draft-lean", status_code=202)
    async def draft_lean(bundle_id: str, request: Request, body: DraftLean | None = None):
        """Ask a model to write a Lean model of the source. The result is a draft for the person to read and approve."""
        approval = bundles.approval(bundle_id)
        if not approval["rules"]:
            raise HTTPException(409, "Write the rules in SPEC.md first.")
        if bundles.read_text(bundle_id, leandraft.PATH) is not None and not (body and body.replace):
            raise HTTPException(409, f"This project already has {leandraft.PATH}.")
        if not (complete or llm.select_providers()):
            raise HTTPException(503, "Drafting is not set up on this server yet.")
        return _start(request, bundle_id, "draft", approval)

    def _view(run: dict, full: bool = True) -> dict:
        out = {k: v for k, v in run.items() if k not in {"owner", "log", "starts"}}
        out["run"] = run_view(run["status"])
        if full:
            return {**out, "log": runner.log(run)}
        return {k: v for k, v in out.items() if k not in {"properties", "theorems", "files", "rules", "draft", "suggestion"}}

    def _run(run_id: str) -> dict:
        run = runs.get(run_id)
        if run is None:
            raise HTTPException(404, "run not found")
        return run

    @app.get("/api/runs")
    async def list_runs(request: Request, bundle_id: str | None = None):
        found = runs.list(None if _operator(request) else _user(request), bundle_id)
        return {"runs": [_view(r, full=False) for r in found]}

    @app.get("/api/runs/{run_id}")
    async def get_run(run_id: str):
        return _view(_run(run_id))

    @app.post("/api/runs/{run_id}/cancel")
    async def cancel_run(run_id: str):
        if _run(run_id)["status"] not in ACTIVE:
            raise HTTPException(409, "This run is already over.")
        return _view(runner.cancel(run_id) or _run(run_id))

    @app.get("/api/runs/{run_id}/proofs")
    async def run_proofs(run_id: str):
        """The Lean files as the kernel accepted them, for the files this run changed."""
        return {"proofs": runs.proofs(_run(run_id)["id"])}

    @app.get("/api/runs/{run_id}/report")
    async def run_report(run_id: str):
        run = _run(run_id)
        if run["status"] in ACTIVE:
            raise HTTPException(409, "This run is not over yet.")
        if run["kind"] != "prove":
            raise HTTPException(409, "Only a proof run has a report.")
        return report.build(run)

    @app.get("/api/runs/{run_id}/stream")
    async def stream(run_id: str, request: Request):
        _run(run_id)

        async def events():
            last, quiet = None, time.monotonic()
            while not runner.closing and not await request.is_disconnected():
                run = await asyncio.to_thread(runs.get, run_id)
                if run is None:
                    return
                text = json.dumps(_view(run))
                if text != last:
                    last, quiet = text, time.monotonic()
                    yield f"event: run\ndata: {text}\n\n"
                elif time.monotonic() - quiet > 15:
                    quiet = time.monotonic()
                    yield ": still here\n\n"
                if run["status"] not in ACTIVE:
                    yield "event: done\ndata: {}\n\n"
                    return
                await asyncio.sleep(settings.stream_interval_seconds)

        return StreamingResponse(events(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

    # ---- pricing (estimates only)
    @app.get("/api/pricing")
    async def pricing_info():
        return {"acu_usd": pricing.ACU_USD, "stages": list(pricing.STAGES), "targets": list(pricing.TARGETS), "settlement": pricing.SETTLEMENT,
                "templates": {k: {"name": v["name"], "properties": v["properties"]} for k, v in pricing.TEMPLATES.items()}}

    @app.post("/api/pricing/estimate")
    async def pricing_estimate(req: EstimateRequest):
        return pricing.estimate(req.target, req.property_count, req.project_size, already_proved=req.already_proved)

    # ---- the built web app
    if settings.static_dir and settings.static_dir.exists():
        root = settings.static_dir.resolve()

        @app.get("/{path:path}", include_in_schema=False)
        async def static(path: str):
            if path.startswith("api/") or path == "api":
                raise HTTPException(404)
            f = (root / path).resolve()
            return FileResponse(f if f.is_file() and root in f.parents else root / "index.html")

    return app
