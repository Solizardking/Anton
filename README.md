# Anton — Clawd's Formal Verification Agent

**Live at [anton.crust.trade](https://anton.crust.trade)** once deployed; see `DEPLOY-FLY.md`.

**Anton** is a specialized formal-verification agent within the Clawd fleet. Designed for Solana and Rust developers, Anton orchestrates the verification lifecycle from source survey and formal specification to proof bundling, submission, and verdict reporting.

Anton uses Clawd's own prover first and can optionally operate Harmonic's Aristotle platform. Project-specific disclosure requires explicit approval, credits cannot be spent without authorization, and verdicts are reported without overstating their guarantees.

Anton is an independent Clawd operator agent, not a Harmonic product. Existing SDK, package, CLI, configuration and manifest identifiers retain their current names for compatibility. Repository: [Solizardking/Anton](https://github.com/Solizardking/Anton).

## Files in this package

| File | What it is |
| --- | --- |
| `ARISTOTLE.md` | The one-shot manifest: identity, mission, capability map, the rails, verdict law, environment, memory pointers, cost calibration, boot sequence. Self-contained — a fresh runtime reading only this file can operate. |
| `README.md` | This file: what the agent is and how a runtime adopts it. |
| `aristotle_solana/` | Python package (v0.1.0): `codegen` (risk_vault template + LLM generator + cargo gate), `agent` (submit/follow/properties/fix loop via aristotlelib), `cli` (`clawd-aristotle`). |
| `aristotle_api/` | FastAPI backend wrapping the package + aristotlelib. |
| `frontend/` | Vite + React + TypeScript UI that calls only the backend. |
| `examples/risk_vault/` | The generated risk_vault crate (identical to `codegen.write_template` defaults) with SPEC, prompt, manifest, wiring notes. |
| `hw/` | `risk_gate.sv` RTL + SPEC + `aristotle.f`; `hw/demo_bug/aristotle.f` builds the seeded `DEMO_CAP_BUG` variant (expect R-2 refuted). Kept at `hw/` because `clawd-aristotle hw` reads it from there. |
| `tests/` | Package tests + backend safety tests (all against a mocked Aristotle). |
| `ergo/` | Ergo Framework supervisor that sits **beside** the FastAPI app (does not replace it). CreditGate + ProjectGate are enforced here; see `ergo/README.md`. |
| `infra/sam/` | AWS SAM template: FastAPI on Lambda (Mangum) + HTTP API + DynamoDB run-record table. |
| `infra/cdk/` | AWS CDK app: private S3 + CloudFront (OAC) for the Vite UI, Ergo on Fargate, Secrets Manager name-only placeholders. |
| `DEPLOY.md` | Ordered commands to deploy to account `468325016687` (`clawd`, `us-east-1`). Validate-only in this repo; do not deploy from a box without credentials. |

## Web app: backend + frontend

A local app for the same workflow: generate or upload a verification target, edit its SPEC, secret-scan it,
submit it to Aristotle with a credit cap, follow the run, answer Aristotle's questions yourself, and read the
property table exactly as returned.

```
make install      # .venv with aristotle_solana + aristotle_api (+ aristotlelib>=3.4), and frontend deps
make dev          # backend http://127.0.0.1:8000  +  frontend http://127.0.0.1:5173
make check        # pytest + frontend typecheck + frontend build
docker compose up --build   # single container on http://127.0.0.1:8000 (UI + API)
```

**`make dev` runs in mock mode by default**: an in-memory Aristotle with sample projects (a completed run
with a refutation, an OUT_OF_BUDGET run, a running task with a pending question). Nothing reaches Harmonic
and no credits move. Set `ARISTOTLE_MODE=live` to use the real service.

AWS deploy (mock by default) is documented in `DEPLOY.md`. Deploy only from the operator Mac with `--profile clawd`. Do not deploy from CI or a box that has no credentials.

**The Paper page** (`/paper` in the UI): the project's own manifesto deck ("SOLANA: SON OF ANTON — A Framework
for the Inevitable Death of Fiat", six slides) and the $CLAWD paper. The paper's source is `docs/CLAWD_PAPER.md`, copied
to `frontend/src/assets/`. Its theorems are in `examples/clawd_paper/proofs/Paper.lean`, copied to
`frontend/public/reference/clawd-paper.lean`. A test keeps the copies equal, and CI checks the proofs with Lean. They are
about small models, not about deployed programs. The hero art is `frontend/public/son-of-anton.jpg`. `docs/reference/son_of_anton_sketch.rs` is the project's early
code sketch, kept as a labelled historical reference only (see `docs/reference/README.md`): it is **not** the
verified program and no verification result covers it.

**The complete front-end experience (Anton):** the dashboard is the landing page — target matrix
(Solana / EVM / Rust / Lean), the six-step workflow (survey → draft spec → approve spec → prove →
re-verify → report), live service status for our prover surfaces (prove/prover/lean.clawdcompute.us,
from `/api/prover` + `/api/health`), an ACU pricing summary, projects, and run history from run records.
`/new` is a six-step verify flow — source (Anton preset, template starter, risk_vault codegen, or
upload) → spec (edit, template draft via `POST /bundles/{id}/draft-spec`, approval gate) → secret scan →
ACU estimate (stages, per-property budgets, prover-first savings) → run (**our prover first** via
`POST /bundles/{id}/prover-first`, per-file holes/closed/remaining; the gated Aristotle lane is optional
and secondary) → results (own-prover report, downloadable). `/pricing` is the full ACU estimator and the
SVM settlement explainer. Report generation is a metered stage: `POST /projects/{id}/report` and
`POST /bundles/{id}/report` assemble a downloadable markdown/JSON report (run record + property table +
recheck for projects; scan + spec approval + prover-first + estimate for bundles) and store it.
The **Anton preset** (`GET /api/presets/son-of-anton`, `POST /api/presets/son-of-anton/bundle`)
loads the real program — `son_of_anton_program` @ 6739080, single-file `lib.rs` (219 lines, Anchor
0.30.1) — with the 2026-12-05 assessment's property list (P0–P4, P1b, P6–P9; P5/P10 crossed out) and is
labelled **"assessment: verify with conditions"**: `execute_trade` moves no funds (DEX CPI is a stub)
and the program-ID discrepancy is unresolved. Preset assets live in `aristotle_api/presets/son_of_anton/`.

## Crust proof agent

The [local-first Crust prototype](docs/crust-proof-agent.md) plans a bounded proof search, optionally uses a loopback model to select a reviewed recipe, and records an independently replayable Lean verdict. It cannot submit to Aristotle or spend credits.

## Our own prover first, Aristotle last

For Lean bundles, Aristotle is only for the lemmas our own prover (lean-prover, DeepSeek-Prover-V2-7B on Fly behind
`https://gateway.musebook.trade/prover`, or a local OpenAI-compatible model such as the Mac MLX server) fails on.

1. `POST /api/bundles/{id}/prover-first` runs our prover on every Lean file that has `sorry`/`admit`. Only proofs that
   lean-prover's own verifier accepted are written into the bundle. The response lists `closed` and `remaining` lemmas.
   This never contacts Harmonic and spends no credits.
2. `POST /api/runs/submit/prepare` for a Lean bundle is refused (409) until step 1 has run on the *current* bundle
   contents, and refused again if nothing is left. The Aristotle prompt is narrowed to the remaining lemmas and says not
   to change any statement; the confirm summary shows `prover_first.closed/remaining`.
3. The existing human approval gate is unchanged: no Aristotle submission without the one-time confirmation token for the
   exact payload (which now includes the lemma list). The key stays in `ARISTOTLE_API_KEY`, read only by aristotlelib.

| Variable | Meaning |
| --- | --- |
| `LEAN_PROVER_URL` | Gateway base, e.g. `https://gateway.musebook.trade/prover`. |
| `LEAN_PROVER_API_KEY` | Gateway bearer key (env only; never logged or returned; name overridable via `LEAN_PROVER_KEY_ENV`). |
| `LEAN_PROVER_LOCAL_URL` | Alternative: local OpenAI-compatible model, e.g. `http://127.0.0.1:8080/v1`; runs the `lean-prover` CLI (`LEAN_PROVER_BIN`) on a throwaway copy of the bundle. Needs lean-prover with `--prompt-style` (Solizardking/lean-prover#2). |
| `ARISTOTLE_REQUIRE_PROVER_FIRST` | Default `true`. `false` disables the gate. |

The prover's cold start (scale-to-zero) can take about a minute; a 503 from the gateway is reported as-is and the run is
never silently rerouted to Aristotle. Verdict wording is unchanged: "formally verified under documented assumptions".

The UI uses Dynamic (email OTP + EVM / Solana / Bitcoin wallets) and sends the Dynamic JWT as a Bearer token. The FastAPI app verifies it against the environment JWKS; `/api/health` is the only unauthenticated API route. Ergo uses a shared service secret, never an anonymous call.

### Environment

| Variable | Default | Meaning |
| --- | --- | --- |
| `ARISTOTLE_MODE` | `mock` | `mock` (no network) or `live` (real Aristotle through aristotlelib). |
| `ARISTOTLE_API_KEY` | unset | Live mode only. Read by aristotlelib inside the server; if unset the SDK's own credentials store (from `aristotle login`) is used. |
| `ARISTOTLE_OPERATORS` | empty | Comma-separated Dynamic user ids that can see every project and start live Aristotle runs. Empty means nobody. |
| `ARISTOTLE_DEFAULT_CAP_CREDITS` | `300` | Cap pre-filled in the UI. |
| `ARISTOTLE_MAX_CAP_CREDITS` | `5000` | Server refuses any cap above this. |
| `ARISTOTLE_CAP_POLL_SECONDS` | `15` | How often the cap watcher reads the balance. |
| `ARISTOTLE_APP_DATA_DIR` | `var` | Bundles and staging dirs. |
| `ARISTOTLE_APP_HOST` / `ARISTOTLE_APP_PORT` | `127.0.0.1` / `8000` | `python -m aristotle_api` bind address. |
| `ARISTOTLE_APP_STATIC_DIR` | unset | Serve a built frontend from the API (the Docker image sets it). |
| `ARISTOTLE_APP_CORS_ORIGINS` | Vite dev origins | Comma-separated. |

### API (all under `/api`, OpenAPI at `/api/docs`)

| Method & path | What it does |
| --- | --- |
| `GET /health` | Mode, version, whether a key is configured (boolean only), cargo/gitleaks presence, 402 halt state. |
| `GET /balance` | Credit balance (read-only). |
| `GET /projects`, `GET /projects/{id}` | Projects; detail = tasks, run status, property table, counterexamples/evidence, artifacts, pending questions, cap-watch state. |
| `GET /projects/{id}/stream` | Server-sent events with live status until the task ends. The UI falls back to polling. |
| `GET /projects/{id}/questions` | Pending questions, verbatim. |
| `POST /projects/{id}/questions/{qid}/answer` | Sends the human's typed answer verbatim. |
| `GET /projects/{id}/fix-prompt` | Proposes fix/resume prompt text. Sends nothing. |
| `POST /projects/{id}/cancel` | Cancels the running task. |
| `POST /codegen` | VaultParams → risk_vault crate; runs the cargo gate if cargo is installed; returns SPEC, PROMPT, parsed `aristotle.toml`, scan. |
| `POST /bundles/upload` | Upload a C/Rust/Verilog folder (multipart, relative paths). |
| `GET /bundles/{id}`, `PUT /bundles/{id}/spec`, `PUT /bundles/{id}/prompt`, `POST /bundles/{id}/scan`, `DELETE /bundles/{id}` | Inspect, edit (rescans), rescan, delete. |
| `POST /runs/submit/prepare` → `POST /runs/submit` | Billed. Prepare returns the confirm summary + one-time token; submit needs that token. |
| `POST /runs/continue/prepare` → `POST /runs/continue` | Billed follow-up task on an existing project, same gate. |
| `GET /runs/watchers` | Cap watchers and an audit list of billed actions taken through this server. |
| `GET /runs/records`, `GET /runs/records/{id}` | Persisted run records (SQLite locally; DynamoDB when `ARISTOTLE_RUNS_TABLE` is set). |
| `GET /bundles/{id}/spec-approval`, `POST /bundles/{id}/spec/approve` | Anton spec-approval gate (Phase 1): current approval state; approve the current SPEC.md (hash-bound, approver recorded). Editing SPEC.md invalidates it. |
| `POST /bundles/{id}/draft-spec` | Deterministic template draft SPEC.md (Solana/EVM/Rust/Lean). Never auto-approved. |
| `POST /projects/{id}/reverify` | Phase 2 independent local Lean re-verification; report stored on the run record. Never upgrades a non-PROVED property. |
| `GET /api/pricing`, `POST /api/pricing/estimate`, `GET /api/templates/{target}` | ACU pricing/estimator and the target property templates (see Pricing). |

### Safety model (enforced server-side, covered by `tests/`)

- **Your work is yours.** A signed-in user can reach only their own bundles, runs and reports. Another user's id
  answers 404. In live mode only an operator (`ARISTOTLE_OPERATORS`) can start, continue, answer or cancel a run.
- **Limits.** Per user: 30 new bundles and 10 prover runs an hour, 100 bundles and 200 MB stored.
- **Simulated means simulated.** In mock mode every status and report says SIMULATED, and none counts as a pass.
- **Confirm before spend.** Submit and continue are two-step. `prepare` checks the bundle and returns a summary
  (project, scope, cap, estimated max spend, balance before/after, exact prompt, file list + content hash) and a
  random one-time token bound to the SHA-256 of that exact payload, including the bundle's content hash. The
  execute call must carry the same payload and token: any change (cap, name, scope, prompt, a SPEC edit) is
  refused, a token is burned on its first use whether it matches or not, and tokens expire after 10 minutes.
  The UI requires ticking an approval box on the confirm screen. Nothing in the server starts a run by itself:
  the fix loop only proposes prompt text, and there is no auto-continue.
- **No credit purchase.** No route, gateway method or UI element buys credits; the balance is read-only.
- **The key stays on the server.** It comes only from `ARISTOTLE_API_KEY` or the SDK's own store, read by
  aristotlelib. No endpoint accepts, returns or logs it; `/health` reports a boolean from
  `aristotlelib.api_request.api_key_source()`; error text is scrubbed of the key and key-shaped strings; a log
  filter redacts it.
- **Questions are human-answered.** They are shown verbatim with Aristotle's suggestions as reference text; the
  only code path that answers one is the answer endpoint, with exactly what the human typed.
- **Verdicts exactly as returned.** Property statuses pass through unchanged (aristotle_solana labels the SDK's
  FAILED as UNRESOLVED, like the web app). Only PROVED is a pass. A run that ended OUT_OF_BUDGET or
  COMPLETE_WITH_ERRORS is shown as "no verdict / partial"; FAILED and CANCELED runs have no verdict either.
- **Secret scan blocks upload.** gitleaks (when installed, with our config so an uploaded `.gitleaks.toml` or
  `.gitleaksignore` can't disable rules) plus a regex scan for keys, PEM blocks, Solana keypair arrays and
  sensitive file names. Any finding, a scanner error, or a bundle changed since its scan blocks prepare and
  submit. Findings show rule/file/line, never the secret. Only the listed files are staged for upload
  (no `target/`, `.git`, symlinks).
- **Cancel at cap, on by default.** Each run gets a watcher that measures spend as the drop in the org balance
  since submit and cancels the task once it reaches the cap. Turning it off is an explicit, confirmed choice.
  If the balance can't be read, the watcher cancels (fail closed), and prepare refuses cancel-at-cap runs when
  the balance is unreadable. Balance is org-wide, so concurrent runs make the watcher cancel early, never late;
  overshoot of up to one poll interval is possible.
- **402 stops everything.** A 402 from Aristotle is returned to the UI as-is, nothing retries or pays, and all
  billed actions are refused (HTTP 423) until the server restarts.
- **Spec approval before submit (Phase 1).** When a bundle has a SPEC.md, submit prepare is blocked (409) until the current spec is approved; the approval's spec_hash is bound into the one-time confirmation token. Per-property budgets are validated (known properties only, sum <= cap); a budget-stopped property is UNRESOLVED / no verdict, never a pass.
- **Independent re-check (Phase 2).** Downloaded Lean artifacts can be re-checked locally (hole scan, Lean kernel on a temp copy, `#print axioms` audit for every theorem). Sources that can run code while Lean checks them are not run. Recheck confirms or flags PROVED properties only and is reported as-is, including when unavailable.
- **Mock by default.** Tests replace Aristotle with an in-memory gateway or a fake `aristotlelib` and block
  non-local sockets.

Branding: the only ticker is $CLAWD; nothing in this app promises returns.

## How a runtime adopts the agent

1. **Load `ARISTOTLE.md`** as the top-level operating document. It sets
   identity, mission, and the rails before anything else.
2. **Load the skill `local_harmonic_aristotle`**
   (`~/workspace/custom-skills/local-harmonic-aristotle/` — SKILL.md plus
   `references/cli-and-quirks.md` and `references/costs-and-credits.md`).
   The manifest is the doctrine; the skill is the command sheet. The
   skill is also published in the hub at
   `themusebook/skills → skills/harmonic-aristotle/`.
3. **Read the onboarding guide** for the full cold-start walkthrough:
   `~/workspace/harmonic-onboarding/ONBOARDING.md` (also
   `harmonic/ONBOARDING.md` in the grant repo). Canonical vendor setup:
   https://aristotle.harmonic.fun/docs/installation.
4. **Read state before proposing work**: `READINESS.md` and `STATUS.md`
   in the memory repo (below).
5. **Follow the boot sequence** in ARISTOTLE.md §9. Boot never submits,
   never continues a run, never buys credits, and never logs in — login
   is the dev's browser act.

## Where its memory lives

The private repo **Solizardking/harmonic-grant** (local tree
`~/workspace/harmonic-grant-repo`) is the agent's durable memory:

- `READINESS.md` — grant-day plan, ordered queue, budget table.
- `STATUS.md` — the verified state of every suite, verdict, submission.
- `CANDIDATES.md` — the post-Dark-7 verification priority list.
- `INDEX.md` + `archive/` — the full work archive (audit, rewrite,
  ceremony, both prover tracks, the Aristotle pilot bundle + results).
- `certora/` — the sister track's suites and toolchain pin sheet.
- `skills/harmonic-aristotle/` — the in-repo copy of the operating skill.
- `agents/aristotle/` — the legacy path for this package's in-repo copy.

Per-run memory lives in a project record file beside each spec (the
pilot README's shape): IDs, balances, bundle hash, scan result, dry-run
line, questions with dispositions, per-property outcomes verbatim.

## What it must never do

The full rails are ARISTOTLE.md §4. The short form:

- Never upload code to Harmonic without the dev's explicit per-project
  approval.
- Never buy credits; never run `aristotle continue` unasked (it starts a
  new billed run).
- Never answer Aristotle's clarifying questions for the dev — surface
  them verbatim, with IDs.
- Never report OUT_OF_BUDGET / OUT_OF_CREDITS as any kind of verdict,
  and never round an unresolved property up.
- Never weaken a property to make a run pass; a refutation is a finding.
- Never open, print, copy, or commit the credentials file
  (`~/.config/aristotle/credentials.json`) or any key material; secrets
  are referred to by name and location only.
- Never create wallets, keys, or accounts, and never register itself
  anywhere — identity acts are the dev's, signed by the dev.

## Status

Prepared 2026-11-25. The agent package is complete and housed in the
grant repo; execution is grant-gated — the Q1 Dark Protocol continuation
waits on the Foundation-route credit decision, and every run waits on
its own per-project approval regardless.

## Pricing — ACU metering, settled on SVM (Solana)

Anton meters work in **ACUs** over three stages (spec drafting,
proof search, report generation). **1 ACU = $0.20 USD.** Anchors (dev,
2026-12-05): spec drafting for a small project = **25–50 ACUs ($5–$10)**;
proving **10 safety properties on a sample ERC20 = 500–1,000 ACUs
($100–$200)**. Targets: Solana, EVM, Rust, and Lean (Lean estimated at the
prover-first rate; all figures are estimates, not measured prices).
Charges are **settled on SVM — Solana — via x402 in USDC on Solana**; ACU
is a metering unit only, not a token, and this repo only records metering
(no wallet signing, no funds move). **Cheaper-always rule:** our own
DeepSeek prover (prove.clawdcompute.us / prover.clawdcompute.us /
lean.clawdcompute.us) runs first and what it closes is not billed at the
external proof-search rate; the metered total is capped at the pre-approved
estimate cap. Full spec: `specs/SOLANA-EVM-VERIFYING-SPEC.md`.
