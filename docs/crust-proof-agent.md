# Crust proof agent: local-first prototype

This is a small, independent lane inside Son of Anton. Inspired by the
[Prover Agent paper](https://arxiv.org/abs/2506.19923), it separates planning,
candidate selection, local verification, and result reporting. The existing
Harmonic routes, project approvals, and credit caps are unchanged.

1. A fixture ID selects a frozen statement and Lean context.
2. A deterministic planner (default), or an explicitly enabled local model,
   chooses a reviewed proof recipe ID. The debit fixture includes a verified
   auxiliary lemma. This prototype does not generate arbitrary lemmas.
3. Lean checks the exact theorem with a heartbeat limit and the harness
   audits axioms. On a retry, the selector sees a failure category and a
   shorter list of options; it cannot rewrite the theorem or execute code.
4. A bounded receipt records first-pass status, per-attempt status, hashes,
   and observed axioms. Replay independently verifies the final proof against
   the frozen fixture. It does not authenticate historical attempt timing or
   provider identity. The receipt is not a deployment or consensus proof.

## Try it locally

Use a trusted Lean 4.36.0 executable, for example the path from
`ELAN_TOOLCHAIN=leanprover/lean4:v4.36.0 elan which lean`.

```sh
LEAN_BIN=$(ELAN_TOOLCHAIN=leanprover/lean4:v4.36.0 elan which lean)
python -m aristotle_solana.crust_agent run debit-conserves \
  --lean "$LEAN_BIN" --budget 2 --out debit-receipt.json
python -m aristotle_solana.crust_agent verify-proof debit-receipt.json \
  --lean "$LEAN_BIN"
```

The first built-in recipe leaves an open goal; the second completes it.
`invalid-unconditional-debit` is a negative control and exits 2 without
a proof. Use a fresh output name for each run.

For the model lane, start your preferred local OpenAI-compatible server and
append `--local-model-port 8091` (substitute the actual loopback port). The
model returns a recipe ID, not Lean source. Use a local server you control
that does not forward prompts to an external provider. An unavailable model
does not trigger a hosted fallback. No credentials, wallet, deployment, or
real Aristotle traffic are needed.

## Scope and integration

The prototype runs reviewed Crust-inspired fixtures only. It is not yet a
general importer for Crust specs, a trained proof model, or a replacement for
the existing Son of Anton prover-first workflow. For a next integration,
admit a reviewed compiler-produced obligation manifest with exact context and
statement hashes, then benchmark held-out families against a no-model lane
under the same budget. Any later Harmonic submission must use the existing
approval, disclosure, and credit controls; this module has no submit path.
