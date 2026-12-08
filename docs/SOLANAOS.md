# SolanaOS integration contract (phase 1)

Runtime: https://github.com/Solizardking/SolanaOS
Research: https://github.com/Solizardking/clawd-autoresearch-wiki

Read-only: GET /api/runs/records/{record_id} with the configured service credential. Preserve verbatim run/property statuses. The helper in aristotle_api/solanaos.py accepts only COMPLETE, has_verdict true, billing_stop false, an exact nonempty reviewed property set with no duplicates, and all statuses PROVED. This is eligibility for independent recheck, not authorization to execute or promote. The helper is not an HTTP route.

For actual proof attempts, retain bundle/spec approval, secret scanning, pricing, prepare/confirm, and capped submit. No automated paid calls in phase 1. POST /api/projects/{project_id}/reverify is separate from Harmonic's verdict and is never inferred from COMPLETE. Artifact and replay binding, property-to-theorem mapping, toolchain pinning, and a trustworthy independent recheck receipt are required before promotion. Existing recheck output alone is insufficient. No automatic approval of code, capital movement or proof claims.

Use pytest tests/test_solanaos_contract.py to test the eligibility helper.
