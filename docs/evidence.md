# Evidence for Crust

Anton proves rules about a Lean model. [Crust](https://github.com/Solizardking/Crust) checks compiled Solana programs. Those are different facts, and Crust's [evidence set](https://github.com/Solizardking/Crust/blob/main/docs/evidence-set.md) keeps them in separate rows. Anton can write the `model` row.

The format is a draft, so this can still change. It all works offline, with no key and no wallet.

```bash
anton evidence make examples/evidence/run /tmp/export     # needs no Lean
anton evidence check /tmp/export                          # needs Lean 4.36.0
```

`make` takes a folder with `run.json`, which is the run as Anton recorded it, and the Lean files as they were sent in. It writes:

| File | What it holds |
|---|---|
| `evidence.json` | The set, in the one spelling that Crust accepts |
| The Lean files | As the kernel judged them, with the proofs filled in |
| `record.json` | The exact statement and axioms of each theorem, and the hash of each file as sent. Crust's draft has no field for these. `check` does not read this file |

## What each verdict means

| In the run | In the export |
|---|---|
| The run is complete and the theorem is PROVED | `proved` |
| The run is complete and the theorem is UNRESOLVED, or a rule has no theorem | `unresolved` |
| The run failed, was canceled or is still going | `unresolved` for what Lean had already seen, `not_run` for the rest. Never `proved` |

`check` trusts nothing in `evidence.json`. It compares each file with its hash and puts every theorem that is called proved to Lean again. It exits with 0 when everything holds and is proved, 1 when something is not, and 2 when it could not finish. Lean can run code in a file while it checks it, so use a container for files from people you don't trust.

[The example](../examples/evidence) is a spending limit for an AI agent: the same model as in Crust's own example. Crust's checker, unchanged, gets the same result from Anton's export.

## What it does not tell you

- Whether the model matches a program. A person has to judge that.
- Anything about compiled code. Anton never writes an `executable` row, and there is no overall verdict.
- Files that import other files of the project, or Mathlib, can be exported but not checked here yet.

## Next

1. A Crust project type: open a reviewed `.crust` example and show its rules and compiler version.
2. Crust's own checks beside Anton's proofs, in separate rows.
3. One page that shows what is proved, what can be repeated and what is missing in both projects.
