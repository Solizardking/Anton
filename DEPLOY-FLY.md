# Deploying to Fly.io (+ Cloudflare)

One Fly app, one machine, one container: FastAPI serves the built UI (same origin, SPA fallback) and the Ergo node
runs beside it. Ergo calls FastAPI over loopback (`ARISTOTLE_BACKEND_URL=http://127.0.0.1:8000`) with a shared
`ARISTOTLE_SERVICE_SECRET`. Mock mode, caps 300/5000. The AWS path in `DEPLOY.md` is blocked by Lambda `AccessDenied`
on the current account; this is the working alternative.

| Piece | Where |
|---|---|
| Image | `Dockerfile.fly` (node build -> Go static Ergo binary -> python slim) |
| Process supervisor | `deploy/fly-entrypoint.sh` (exits if either process exits, so Fly restarts) |
| Config | `fly.toml` (shared-cpu-1x, 256 MB, auto-stop, min 0, 1 GB volume at `/data`) |
| Run records | SQLite at `/data/runs.sqlite` (do not set `ARISTOTLE_RUNS_TABLE`) |
| Ergo health | `127.0.0.1:8081/healthz` (read-only; checks `/api/health` and an authenticated `/api/runs/watchers`) |

## First deploy

```bash
fly apps create aristotle-agent
fly secrets set --stage ARISTOTLE_SERVICE_SECRET="$(openssl rand -hex 32)"
fly deploy --ha=false          # --ha=false keeps one machine / one volume
```

## Secrets (names only — set on the Mac, never committed)

LLM/codegen runs on our gateway / OpenRouter — Anthropic is not used. Our own
Lean prover is the only prover by default (prover-only, fail-closed).

```bash
fly secrets set -a aristotle-agent GATEWAY_API_KEY=<gateway key> OPENROUTER_API_KEY=<openrouter key> LEAN_PROVER_API_KEY=<prover key>
```

`ARISTOTLE_API_KEY` (Harmonic) is NOT required. It is only needed for the
opt-in Harmonic fallback, which additionally requires the plain env vars
`ARISTOTLE_PROVER_ONLY=false` and `ARISTOTLE_ALLOW_HARMONIC_FALLBACK=true`
(both, explicitly).

## Custom domain behind Cloudflare

```bash
fly certs add anton.clawdcompute.us
```

Create `CNAME anton -> aristotle-agent.fly.dev` in the Cloudflare zone, SSL mode `Full`.
Fly can only validate the cert while the record is **DNS-only (grey cloud)**: create it grey, wait for
`fly certs check anton.clawdcompute.us` to say Issued, then switch it to proxied (orange cloud). With a proxied
record and no cert Cloudflare returns 525. Cloudflare `Full` (non-strict) does not validate the origin cert chain, so a
later Fly renewal that cannot complete behind the proxy will not break the site; to make renewals clean, add the
`_acme-challenge` CNAME that `fly certs setup anton.clawdcompute.us` prints.

## Who can see and do what

Anyone who signs in gets their own bundles and runs, and nothing of anyone else's. To give someone access to
everything, and to live Aristotle runs, list their Dynamic user id:

```bash
fly secrets set -a aristotle-agent ARISTOTLE_OPERATORS=<dynamic user id>[,<another>]
```

With nobody listed, nobody but the Ergo service can start a live run. Each user can create 30 bundles and start 10
prover runs an hour.

## Checks

```bash
curl -s https://anton.clawdcompute.us/api/health                      # 200, mode=mock
curl -s -o /dev/null -w '%{http_code}\n' https://anton.clawdcompute.us/api/runs/watchers   # 401 without a token
fly ssh console -C "python -c \"import urllib.request;print(urllib.request.urlopen('http://127.0.0.1:8081/healthz').read().decode())\""
```

## Dynamic

Add the custom URL (`https://anton.clawdcompute.us`, and `https://aristotle-agent.fly.dev` if you use it) to the
Dynamic dashboard under Security -> Allowed Origins, with Email OTP and Embedded Wallets enabled. Otherwise sign-in fails.
