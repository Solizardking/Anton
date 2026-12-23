# Contributing to Son of Anton

This is the developer entry point for the local mathematical proof prototype in Son of Anton. Son of Anton is an independent Clawd project; it is not a Harmonic product.

This guide deliberately covers only reviewed, synthetic Lean model fixtures. It is not a guide to running the hosted application, uploading projects, external proof services, security assessments, wallets, trading, billing, or deployment. The repository is a development workspace, not a public release announcement.

## Prerequisites

- Repository access granted by a maintainer.
- Python 3.11 or later.
- A trusted local Lean 4.36.0 installation from the [Lean project](https://lean-lang.org/).
- Git for contributing changes.

No web application setup, environment secrets, wallet, provider account, or API credits are needed for this lane.

## Local proof smoke test

From the repository root, on the branch being reviewed, use a fresh temporary output directory. The proof module uses the Python standard library; an editable install of the application and its server extras is not needed. Run with a clean development environment and a trusted local Lean installation. On macOS/Linux:

```sh
LEAN_BIN=$(ELAN_TOOLCHAIN=leanprover/lean4:v4.36.0 elan which lean)
"$LEAN_BIN" --version
PROOF_OUT=$(mktemp -d)
python3 -m aristotle_solana.crust_agent run credit-identity \
  --lean "$LEAN_BIN" --budget 2 --out "$PROOF_OUT/identity.json"
python3 -m aristotle_solana.crust_agent verify-proof "$PROOF_OUT/identity.json" \
  --lean "$LEAN_BIN"
```

Expected result: a proved arithmetic identity and exit status 0 for its independent replay. The output records the fixture and proof hashes, attempt budget, observed axioms, and Lean version. No hosted model or external service participates.

For one slightly richer example, see the existing [Crust proof prototype](docs/crust-proof-agent.md). Its intentionally false arithmetic fixture should remain unresolved; a negative-control receipt is not a proof.

## Contributor checks

The local proof module has a focused standard-library unit-test suite. From the repository root:

```sh
python3 -m unittest discover -s tests -p test_crust_agent.py
CRUST_TEST_LEAN="$LEAN_BIN" python3 -m unittest discover -s tests -p test_crust_agent.py
```

The first command covers lightweight harness behavior. The second additionally exercises the real Lean executable, including the positive fixture, receipt replay, and negative controls. A skipped real-Lean test is not a kernel-checked result. If you cannot run Lean locally, label the result as such.

## What to contribute first

- Documentation and reproducible examples for the frozen arithmetic fixtures.
- Additional small, self-contained mathematical identities with reviewed statements and proof recipes.
- Clearer receipt interpretation and version compatibility notes.
- Test improvements that preserve the fixed statement and report unresolved results honestly.

Keep model-generated text out of executable proof source. Keep tests restricted to reviewed local mathematical fixtures, with deterministic bounds and no remote fallback. Avoid expanding this contribution lane into general-purpose execution or security testing.

## Pull request checklist

1. Describe the theorem or documentation change, the expected outcome, and any assumptions.
2. Include a focused regression test for a code or fixture change. Record the Lean version and actual check results; label unrun checks.
3. Clearly distinguish proof of a mathematical model from proof of a compiled executable or deployed application.
4. Include only synthetic inputs and minimal relevant evidence. Never commit credentials, private source bundles, API responses containing personal information, or unreviewed artifacts.
5. Keep changes reviewable and scoped. A maintainer must review any proposed changes beyond this local lane.

The repository contains an [Apache License 2.0 text](LICENSE); preserve existing notices and attribution. This guide does not change licensing, grant repository access, or authorize publication of third-party material. Before distributing a release, maintainers should review the intended license coverage, third-party notices, repository history and rights to included assets, and make a separate release decision.

## Reporting problems

For ordinary documentation errors or reproducible mathematical fixture issues, use the repository's permitted issue workflow and provide the commit, tool version, and expected versus actual outcome. For confidential data or a possible sensitive issue, contact the maintainer privately; do not include sensitive material in issues, pull requests, or logs.

A passing fixture is evidence about the stated model only. The local prototype is not a general verifier of arbitrary software, a production security audit, or a guarantee about funds, consensus, hardware, or deployment.
