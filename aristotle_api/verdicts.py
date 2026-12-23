"""Verdict mapping. Statuses are passed through exactly as returned; we only add a classification.

Rules:
  * A property's `status` string is never rewritten here (aristotle_solana.agent already labels the
    SDK's FAILED as UNRESOLVED, the web app's name for it).
  * Only PROVED counts as a pass. Nothing else is ever shown as a pass.
  * In mock mode nothing was verified, so every status says "SIMULATED" and none is a pass.
  * A run that ended OUT_OF_BUDGET or COMPLETE_WITH_ERRORS is "no verdict / partial": its properties are
    shown as returned, but the run has no final verdict.
"""

from __future__ import annotations

from aristotle_solana.agent import PARTIAL

PROPERTY_KIND = {
    "PROVED": "proved",
    "REFUTED": "refuted",
    "UNRESOLVED": "unresolved",
    "FAILED": "unresolved",
    "IN_PROGRESS": "in_progress",
    "REMOVED": "removed",
}

RUNNING = {"QUEUED", "IN_PROGRESS"}
NO_VERDICT_LABEL = "no verdict / partial"


SIMULATED = "SIMULATED"


def property_view(p: dict, task_status: str | None, simulated: bool = False) -> dict:
    status = str(p.get("status", "UNKNOWN"))
    kind = PROPERTY_KIND.get(status.upper(), "unknown")
    if simulated:
        status, kind = f"{SIMULATED}: {status}", "simulated"
    final = (task_status or "").upper() == "COMPLETE"
    return {
        **p,
        "status": status,
        "kind": kind,
        "is_pass": kind == "proved",
        "final": final,
    }


def task_view(status: str | None) -> dict:
    s = (status or "UNKNOWN").upper()
    if s == "COMPLETE":
        label, has_verdict = "complete", True
    elif s in PARTIAL:
        label, has_verdict = NO_VERDICT_LABEL, False
    elif s in RUNNING:
        label, has_verdict = "running", False
    elif s == "CANCELED":
        label, has_verdict = "canceled (no verdict)", False
    elif s == "FAILED":
        label, has_verdict = "failed (no verdict)", False
    else:
        label, has_verdict = "unknown (no verdict)", False
    return {"status": status or "UNKNOWN", "label": label, "has_verdict": has_verdict,
            "partial": s in PARTIAL, "running": s in RUNNING}


def summarize(props: list[dict], task_status: str | None, simulated: bool = False) -> dict:
    counts: dict[str, int] = {}
    for p in props:
        counts[p["kind"]] = counts.get(p["kind"], 0) + 1
    tv = task_view(task_status)
    all_proved = bool(props) and tv["has_verdict"] and all(p["kind"] == "proved" for p in props)
    if simulated:
        overall = "simulated run: nothing was verified"
    elif not tv["has_verdict"]:
        overall = tv["label"]
    elif all_proved:
        overall = "all properties PROVED"
    elif counts.get("refuted"):
        overall = f"{counts['refuted']} REFUTED"
    else:
        overall = "not all properties PROVED"
    return {"counts": counts, "all_proved": all_proved, "overall": overall}
