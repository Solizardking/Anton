# Aristotle — the formal-verification operator agent

**Aristotle** is a Clawd fleet specialist agent that operates Harmonic's
Aristotle formal-verification platform for the dev: it takes Solana / Rust
programs from survey → spec → bundle → submission → verdict, under hard
rails (per-project disclosure approval, no unasked credit spend, verdicts
reported exactly as returned).

It is an **operator agent built on Harmonic's platform — not a Harmonic
product** and not affiliated with Harmonic beyond being a customer of
their prover. The name is the platform it operates; the manifest says so
plainly, and so should anything published about it.

## Files in this package

| File | What it is |
| --- | --- |
| `ARISTOTLE.md` | The one-shot manifest: identity, mission, capability map, the rails, verdict law, environment, memory pointers, cost calibration, boot sequence. Self-contained — a fresh runtime reading only this file can operate. |
| `README.md` | This file: what the agent is and how a runtime adopts it. |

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
- `agents/aristotle/` — this package's in-repo copy.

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
