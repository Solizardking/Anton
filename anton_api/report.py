"""The report on a finished run, as Markdown."""

from __future__ import annotations

import time

from anton import pricing, specdraft
from anton.verdicts import run_view


def _cell(text) -> str:
    return " ".join(str(text or "").split()).replace("|", "\\|")


def _when(t: float | None) -> str:
    return time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime(t)) if t else "not recorded"


def build(run: dict) -> dict:
    view, props, files = run_view(run["status"]), run.get("properties") or [], run.get("files") or []
    texts = {r["name"]: r["text"] for r in run.get("rules") or []}
    meter = pricing.estimate(specdraft.target_for(run.get("project_kind") or ""), len(props), "small", ["report_generation"])["total"]
    lines = [f"# Anton report: {_cell(run.get('name'))}", "",
             f"**{run['summary']['overall'].capitalize()}.**" if run.get("summary") else f"**{view['label'].capitalize()}.**", "",
             f"- Run: `{run['id']}`, {view['label']}, finished {_when(run.get('finished_at'))}",
             f"- Project contents (SHA-256): `{run.get('content_hash')}`"]
    if run.get("approved_by"):
        lines.append(f"- Rules and Lean statements approved by `{_cell(run['approved_by'])}` on {_when(run.get('approved_at'))}")
    lean = sorted({f["lean"] for f in files if f.get("lean")})
    if lean:
        lines.append(f"- Checked by the kernel of {', '.join(lean)}")
    if run.get("error"):
        lines += ["", f"It stopped because: {_cell(run['error'])}"]
    if not view["has_verdict"]:
        lines += ["", "This run did not finish, so it has no verdict. Anything below is partial."]
    lines += ["", "## Properties", "", "| Property | Status | Rule | Why not |", "|---|---|---|---|"]
    lines += [f"| `{_cell(p['name'])}` | {p['status']} | {_cell(texts.get(p['name']))} | {_cell(p.get('why'))} |" for p in props]
    lines += ["", "PROVED means the Lean kernel accepted the theorem of that name, with its statement unchanged, using only Lean's three "
              "standard axioms. UNRESOLVED means it was not proved. It does not mean the rule is false.", "", "## What Lean was asked", ""]
    for p in props:
        if p.get("type"):
            lines += [f"`{p['theorem']}` in `{p['file']}`:", "", "```lean", p["type"], "```", ""]
    if files:
        lines += ["## Files", "", "| File | Open proofs before | After | SHA-256 as sent |", "|---|---|---|---|"]
        lines += [f"| `{_cell(f['file'])}` | {len(f['open_before'])} | {len(f['open_after'])} | `{f['sha256']}` |" for f in files]
        lines.append("")
    warned = [f for f in files if f.get("cautions")]
    if warned:
        lines += ["## Read these files yourself", "", "They define syntax or run code while Lean checks them, so their text can mean something "
                  "other than it seems:", ""]
        lines += [f"- `{_cell(f['file'])}` uses {', '.join(f'`{c}`' for c in f['cautions'])}" for f in warned] + [""]
    lines += ["## What this does not cover", "",
              "The proofs are about the Lean text above. They do not cover the compiler, code that the Lean does not model, a rule that says "
              "the wrong thing, or a deployed program that differs from the source. This is not an audit.", "",
              f"Size of this report: {meter['acu_low']:g} to {meter['acu_high']:g} ACU, an estimate. Nothing was charged."]
    return {"run_id": run["id"], "markdown": "\n".join(lines) + "\n", "metering": meter}
