"""What Anton is allowed to call proved.

* PROVED: the Lean kernel accepted the theorem, its statement is the one that was approved, and it rests on nothing but
  Lean's three standard axioms. This is the only pass.
* UNRESOLVED: anything else. It never means "false", and it never means "probably fine".

A run has a verdict only when it is COMPLETE, meaning every Lean file was put to the kernel. A run that failed or was
canceled has none, whatever it managed to prove on the way.
"""

from __future__ import annotations

PROVED, UNRESOLVED = "PROVED", "UNRESOLVED"
STANDARD_AXIOMS = frozenset({"propext", "Classical.choice", "Quot.sound"})

LABELS = {
    "QUEUED": "waiting for its turn",
    "RUNNING": "running",
    "COMPLETE": "complete",
    "FAILED": "failed (no verdict)",
    "CANCELED": "canceled (no verdict)",
}
ACTIVE = frozenset({"QUEUED", "RUNNING"})


def run_view(status: str | None) -> dict:
    s = status or "UNKNOWN"
    return {"status": s, "label": LABELS.get(s, "unknown (no verdict)"), "has_verdict": s == "COMPLETE", "active": s in ACTIVE}


def judge(name: str, row: dict | None, changed: bool, missing: bool) -> tuple[str, str | None]:
    """(status, why not) for one theorem, from the kernel's report on it."""
    if changed:
        return UNRESOLVED, "Its statement is not the one that was sent in."
    if missing or row is None:
        return UNRESOLVED, "Lean did not report on this theorem."
    axioms = set(row.get("axioms") or [])
    if "sorryAx" in axioms:
        return UNRESOLVED, "The proof is still open, or it uses another theorem whose proof is open."
    extra = sorted(axioms - STANDARD_AXIOMS)
    if extra:
        return UNRESOLVED, "It rests on extra assumptions: " + ", ".join(extra) + "."
    return PROVED, None


def summarize(properties: list[dict], status: str | None) -> dict:
    proved = sum(p.get("status") == PROVED for p in properties)
    total = len(properties)
    view = run_view(status)
    done = view["has_verdict"] and total > 0 and proved == total
    if not view["has_verdict"]:
        overall = view["label"]
    elif not total:
        overall = "there was nothing to prove"
    elif done:
        overall = f"all {total} proved"
    else:
        overall = f"{proved} of {total} proved"
    return {"proved": proved, "unresolved": total - proved, "total": total, "all_proved": done, "overall": overall}
