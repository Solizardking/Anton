# Ergo supervisor (beside FastAPI)

This directory is an [Ergo Framework](https://ergo.services/) (`ergo.services/ergo`, v3.3.0 / `v1.999.330`) node that runs **next to** the existing FastAPI backend and Vite UI. It does not replace them, does not change their routes, and does not speak HTTP to the browser. The Python package (`aristotle_solana`, `aristotle_api`, `clawd-aristotle`) stays the worker and the web app.

```
Vite UI  →  FastAPI (:8000)  →  aristotlelib / clawd-aristotle
                 ↕ (same rails, later)
         Ergo supervisor node (this package)
            ├── credit_gate     (enforced)
            ├── project_gate    (enforced)
            ├── generator       (stub)
            ├── verifier        (stub; submit only after a token + cap check)
            ├── fix_loop        (stub; propose-only)
            └── reporter        (exact verdicts; OUT_OF_BUDGET is not a verdict)
```

## Rails (this slice)

- **Own backend only.** Generator, Verifier and FixLoop call this repo's FastAPI app (`ARISTOTLE_BACKEND_URL`, default `http://127.0.0.1:8000`). Go never talks to Aristotle, aristotlelib, or Anthropic itself. Deployed calls send `ARISTOTLE_SERVICE_SECRET` as a Bearer token; the API never accepts anonymous Ergo traffic.
- **Mock by default.** `ARISTOTLE_MODE` is `mock` unless set to `live`. The FastAPI app is also mock by default. Live submit still has to pass the Go gates and the backend's prepare/confirm + cap.
- **Credit cap.** Default 300 credits, hard max 5000 (`ARISTOTLE_DEFAULT_CAP_CREDITS` / `ARISTOTLE_MAX_CAP_CREDITS`). A cap above the max, or spend that would exceed the approved cap, is refused.
- **Per-project OK.** `project_gate` issues a one-time token bound to the exact intent (action, project, cap, prompt, bundle hash). `verifier` will not treat a submit as authorized without a valid unused token. The token is burned on first use, match or not. Tokens expire after 10 minutes.
- **No keys in code.** `ARISTOTLE_API_KEY` and `ANTHROPIC_API_KEY` are read from the environment only, as a boolean “configured?” flag. Values are never stored on the config struct, logged, or returned.
- **No mainnet.** This node does not deploy, sign, or talk to a chain.
- **Verdicts.** Property statuses pass through unchanged. Only `PROVED` is a pass. A task status of `OUT_OF_BUDGET` (or `COMPLETE_WITH_ERRORS`) is a billing/partial stop, not a verification verdict.

## Run

```bash
cd ergo
go test ./...
go run ./cmd/aristotle-ergo
```

The node starts as `aristotle-ergo@localhost` with the network disabled. Stop it with Ctrl-C. The FastAPI app is unchanged: `make dev` still serves the UI at `:5173` and the API at `:8000`.

Environment (same names as the Python app, plus the two key names which are never printed):

| Variable | Default | Meaning |
| --- | --- | --- |
| `ARISTOTLE_MODE` | `mock` | `mock` or `live` (live submit is refused in this slice). |
| `ARISTOTLE_DEFAULT_CAP_CREDITS` | `300` | Cap used when a request does not name one. |
| `ARISTOTLE_MAX_CAP_CREDITS` | `5000` | Hard ceiling; anything above is refused. |
| `ARISTOTLE_API_KEY` | unset | Presence only; aristotlelib would read it in a later slice. |
| `ANTHROPIC_API_KEY` | unset | Presence only; used by `clawd-aristotle gen llm`. |

Generator calls `POST /api/codegen`. Verifier, after the Go token and cap check, calls `POST /api/runs/submit/prepare` then `POST /api/runs/submit`. FixLoop calls `GET /api/projects/{id}/fix-prompt` (propose only). Questions are returned verbatim and never answered by Ergo.

## Tests

```bash
cd ergo && go test ./...
# from the repo root, the existing Python suite is unchanged:
python -m pytest -q
```
