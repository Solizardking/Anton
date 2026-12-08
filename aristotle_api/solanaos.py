"""Read-only strict eligibility for independent recheck, never promotion."""

def eligible_for_recheck(record: dict, required: list[str]) -> bool:
    if not isinstance(record, dict) or not isinstance(required, list):
        return False
    if not required or any(not isinstance(n, str) or not n.strip() for n in required):
        return False
    if len(set(required)) != len(required):
        return False
    run = record.get("run")
    if not isinstance(run, dict) or run.get("status") != "COMPLETE" or run.get("has_verdict") is not True:
        return False
    if record.get("billing_stop") is not False:
        return False
    props = record.get("properties")
    if not isinstance(props, list) or len(props) != len(required):
        return False
    names = []
    for p in props:
        if not isinstance(p, dict) or p.get("status") != "PROVED":
            return False
        name = p.get("name")
        if not isinstance(name, str):
            return False
        names.append(name)
    return len(set(names)) == len(names) and set(names) == set(required)
