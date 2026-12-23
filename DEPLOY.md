# Deploying Anton

One Fly app with one small machine. It serves the API and the web app, and keeps its records in SQLite on a volume.

| | |
|---|---|
| App | `anton-bavxdg` |
| Address | https://anton.crust.trade |
| Settings | `fly.toml` |
| Data | the volume mounted at `/data` |

## Deploy

```bash
fly deploy -a anton-bavxdg --ha=false     # --ha=false keeps it to one machine, because there is one volume
```

The machine stays on. A proof can take half an hour, and a sleeping machine would cut it off. A deploy interrupts runs in progress, and they start over by themselves when the new version is up.

## Secrets

Set them in your own terminal, so they are not saved in the shell's history:

```bash
read -s K && fly secrets set LEAN_PROVER_API_KEY="$K" -a anton-bavxdg; unset K
```

| Name | Needed for | Looks like |
|---|---|---|
| `LEAN_PROVER_API_KEY` | every run | `lpk_…` or `lpw_…` |
| `GATEWAY_API_KEY` | drafting Lean models | `mbg_live_…` |
| `OPENROUTER_API_KEY` | drafting, if the gateway fails | `sk-or-…` |
| `ANTON_SERVICE_SECRET` | `ergo/` and the smoke test | a long random string |

`ANTON_OPERATORS` takes Dynamic user ids, separated by commas. They can see every project and have no limits. Leave it out and nobody can.

## Domain and sign-in

- DNS: `CNAME anton → anton-bavxdg.fly.dev`, set to **DNS only** in Cloudflare. Check it with `fly certs check anton.crust.trade`.
- The id in `fly.toml` is a **live** Dynamic environment that Anton shares with ClawdMail, so the sign-in page can show its name and both have the same users. To give Anton its own, change the id in both places, `[build.args]` and `[env]`, and deploy. People then sign up again, and their projects stay with the old account.
- Never use that id on your own machine or in tests. Make a sandbox environment for those.
- In the Dynamic dashboard, for that environment, add `https://anton.crust.trade` under Security → Allowed Origins. Sign-in fails without it.

## Check it

```bash
curl https://anton.crust.trade/api/health
curl -o /dev/null -w '%{http_code}\n' https://anton.crust.trade/api/runs        # 401 without signing in
ANTON_SERVICE_SECRET=… python3 scripts/smoke.py https://anton.crust.trade       # a full run on a throwaway project
```

## Coming from the version before 0.2

- Settings that started with the old name now start with `ANTON_`. The keys in the table above keep their names.
- Projects on the volume stay. Records of old runs stay in the database but are not shown, because they came from a different prover.
- The volume keeps its first name. Fly cannot rename one.

## Somewhere else

`docker compose up --build` runs the same image. Give it `/data` to keep and port 8000.
