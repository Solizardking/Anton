# Anton

Anton proves that a program follows its rules. You write the rules in plain words, approve them, and a prover looks for the proofs. A separate check by the Lean kernel decides whether each one holds.

Live at **[anton.crust.trade](https://anton.crust.trade)**. Part of the Clawd Compute family.

**Preview.** It has not been audited. A proof covers a model of a program, so don't rely on it alone to protect real funds.

## How it works

1. **Rules.** `SPEC.md` lists what must always be true, one named rule each.
2. **Model.** A Lean file in `proofs/` restates the program and has one theorem per rule, with the same name. Anton can draft it from Rust, Anchor, Solidity, Verilog or Lean source.
3. **You approve.** You read the rules and the Lean file. The approval is tied to their exact contents, so any change needs a new one.
4. **Prove.** The prover fills every `sorry`. It can fail and try again.
5. **Check.** The finished file goes to the Lean kernel in a second request, next to the file you approved. The statements must be the same, and nothing may be assumed.

Each rule ends as **PROVED** or **UNRESOLVED**. Unresolved is not the same as false. A run that stopped early has no verdict.

### What a proof does not tell you

It covers the Lean model, not the compiled program. Whether the model matches the code, and whether the rules are the right ones, is for you to judge. That is why step 3 exists.

## Run it

You need Python 3.11+, Node 22+, a [Dynamic](https://www.dynamic.xyz) environment for sign-in, and a key for the prover.

```bash
make install
cp .env.example .env      # add DYNAMIC_ENVIRONMENT_ID and LEAN_PROVER_API_KEY, and GATEWAY_API_KEY for drafting
make dev                  # http://127.0.0.1:5173
```

Without a prover key everything works except starting a run. There is no simulated mode: Anton never shows a made-up result.

### From the command line

```bash
anton new vault ./risk_vault      # a Solana risk vault with 11 rules and its Lean model
anton prove ./risk_vault          # fill the open proofs and check everything
anton check ./risk_vault          # check only, no file is changed
```

`prove` and `check` exit with 0 when everything is proved, 1 when something is not, and 2 when there is no verdict.

## What is in here

| Path | What it is |
|---|---|
| `anton/` | The engine and the `anton` command |
| `anton_api/` | The web API: projects, approvals, background runs, reports |
| `frontend/` | The web app (React) |
| `ergo/` | Optional: proves several projects at once, for other agents |
| `examples/risk_vault` | A Solana program with its rules and proofs |
| `examples/risk_gate` | The same idea in hardware: Verilog with 7 proofs |
| `examples/clawd_paper` | The theorems in the [CLAWD paper](docs/CLAWD_PAPER.md) |

More: [contributing](CONTRIBUTING.md) · [the local proof lab](docs/crust-proof-agent.md) · [evidence for Crust and the research page](docs/evidence.md) · [SolanaOS](docs/SOLANAOS.md) · [security](SECURITY.md) · [releasing](docs/PUBLICATION-CHECKLIST.md)

`docker compose up --build` runs the whole thing in one container.

## Safety

- Sign-in is by Dynamic. Each person sees only their own projects and runs.
- Uploads are scanned for secrets, and a project with one in it cannot be run.
- Keys stay on the server. Each goes only to its own service, and none is logged or returned.
- Uploaded code is never run. Lean files are checked by the prover service, not on this server.
- A run makes no payments. Prices are shown as a guide and nothing is charged.

## Tests

```bash
make check
ANTON_TEST_LEAN=$(elan which lean) make test    # also checks the example proofs with Lean 4.36.0
```

The paper is kept in two places, and so is its Lean file. A test makes sure the copies are equal.

Licensed under [Apache 2.0](LICENSE).
