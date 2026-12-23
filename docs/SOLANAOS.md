# SolanaOS

[SolanaOS](https://github.com/Solizardking/SolanaOS) can read a finished Anton run and decide whether to check it again.

- Read a run with `GET /api/runs/{id}` and the service secret as a bearer token.
- `anton_api/solanaos.py` says whether a run qualifies. It must be complete, and its rules must be exactly the ones that were reviewed, with no duplicates and every one `PROVED`.
- Qualifying means "worth checking again". It is not permission to deploy, trade or move funds.

Before anything is promoted, SolanaOS needs its own check: the same source and statements by hash, a pinned Lean version, an allowed list of axioms, and a receipt that ties them together.

SolanaOS cannot approve a project's rules. A person does that in Anton.

Test the helper with `pytest tests/test_solanaos_contract.py`.
