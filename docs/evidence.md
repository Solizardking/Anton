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

## Crust projects

In the web app, **New project** has six example programs from Crust. The project page lists the rules that the program declares, with the compiler version, its hash and the commit they come from. They carry no status there. What has been checked is under **Evidence**.

Crust's own parser read those rules when the examples were copied in, and Anton shows them only for a file that is still exactly the same. `python3 scripts/crust_examples.py --crust ../crust` copies them again from a newer Crust and has Crust prove them again. It needs Z3 and Lean 4.36.0, and takes a minute or two.

### The two kinds of evidence

The project page puts them side by side:

| Side | Where it comes from | When it counts |
|---|---|---|
| The compiled program | Crust's own `executable` row, made when the example was copied in and shown as Crust wrote it. Anton did not run it | Only for a `.crust` file with exactly the same SHA-256. One changed byte and it says there is no result |
| The Lean model | The newest complete run in Anton | Only while the project's Lean files are the ones that run judged. After an edit it says so |

There is no total and no overall verdict. A proved model does not make the program side better, and the other way round. Neither side says anything about what is deployed: the program row names the hash of the bytes Crust compiled, and nobody compared that with the chain.

The agent budget comes with a Lean model and two rules about that model, so you can run it straight away. The others have no model yet. All six are unaudited examples.

## The research page

**Research** in the web app covers both projects: what is proved, who can repeat it and what is missing. Every number on it comes from `scripts/research.py`, which asks Lean about every Lean file in Crust and in Anton's examples, and has Crust prove its six devnet programs again. The one result it only copies is marked as such.

```bash
python3 scripts/research.py --crust ../crust --lean "$(command -v lean)"
```

It takes about a minute and writes `frontend/src/assets/research.json`. Programs and models are counted apart. Which model belongs to which program is written down in the script by a person.

## What it does not tell you

- Whether the model matches a program. A person has to judge that.
- Anything about compiled code. Anton never writes an `executable` row. It shows the ones Crust wrote for its own examples.
- Files that import other files of the project, or Mathlib, can be exported but not checked here yet.

## Next

1. Crust's checks for a program you wrote yourself. That needs a place to run Crust, so today only the examples have a result.
2. A check for Lean files that import other files, so the research page can cover them.
