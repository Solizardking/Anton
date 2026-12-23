"""For SolanaOS: may a finished run be considered for an independent re-check? Never a permission to do anything."""


def eligible_for_recheck(run: dict, required: list[str]) -> bool:
    """True only for a COMPLETE run whose properties are exactly `required`, each of them PROVED."""
    if not isinstance(run, dict) or not isinstance(required, list) or not required:
        return False
    if any(not isinstance(n, str) or not n.strip() for n in required) or len(set(required)) != len(required):
        return False
    if run.get("kind") != "prove" or run.get("status") != "COMPLETE":
        return False
    props = run.get("properties")
    if not isinstance(props, list) or not all(isinstance(p, dict) and p.get("status") == "PROVED" for p in props):
        return False
    names = [p.get("name") for p in props]
    return len(names) == len(required) and set(names) == set(required)
