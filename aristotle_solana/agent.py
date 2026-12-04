"""Aristotle Solana agent: submit, follow, read properties, and drive fix loops.

Uses the aristotlelib SDK (>=3.4) for projects, tasks and the properties table.
"""

from __future__ import annotations

import asyncio
import json
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

try:
    from aristotlelib import AgentQuestionsSetting, Project, TaskStatus
except ImportError:  # codegen and tests work without the SDK installed
    Project = None  # type: ignore
    AgentQuestionsSetting = None  # type: ignore
    TaskStatus = None  # type: ignore

PARTIAL = {"COMPLETE_WITH_ERRORS", "OUT_OF_BUDGET"}


@dataclass
class RunResult:
    project_id: str
    task_status: str
    summary: str
    properties: list[dict]

    @property
    def refuted(self) -> list[dict]:
        return [p for p in self.properties if str(p.get("status", "")).upper() == "REFUTED"]

    @property
    def unresolved(self) -> list[dict]:
        return [p for p in self.properties if str(p.get("status", "")).upper() in {"UNRESOLVED", "IN_PROGRESS"}]

    def table(self) -> str:
        rows = [f"{'STATUS':<11} NAME"]
        for p in self.properties:
            rows.append(f"{str(p.get('status', '?')):<11} {p.get('name', p.get('id', '?'))}")
        return "\n".join(rows)


def _require_sdk() -> None:
    if Project is None:
        raise SystemExit('aristotlelib is not installed: uv tool install "aristotlelib>=3" (and pip install it here)')


STATUS_LABEL = {"FAILED": "UNRESOLVED"}  # the web app's name for FAILED


async def properties_async(project_id: str) -> list[dict]:
    """The project's properties via aristotlelib's Declaration API (3.4+).
    Falls back to `aristotle properties --json` on older installs."""
    try:
        from aristotlelib.declaration import Declaration, DeclarationType

        decls = await Declaration.list_all_for_project(project_id, declaration_type=DeclarationType.PROPERTY)
        return [
            {
                "name": d.name,
                "status": STATUS_LABEL.get(d.status.name, d.status.name),
                "evidence": d.evidence.name if d.evidence else None,
                "why": d.evidence_message or d.failure_message,
                "source": f"{d.source_file}:{d.source_line}" if d.source_file else None,
                "artifacts": d.artifact_paths,
            }
            for d in decls
        ]
    except ImportError:
        pass
    exe = shutil.which("aristotle")
    if not exe:
        return []
    r = subprocess.run([exe, "properties", project_id, "--json"], capture_output=True, text=True)
    try:
        data = json.loads(r.stdout) if r.returncode == 0 else []
        return data if isinstance(data, list) else data.get("properties", [])
    except json.JSONDecodeError:
        return []


def properties(project_id: str) -> list[dict]:
    return asyncio.run(properties_async(project_id))


async def _finish(project, task, interactive: bool) -> RunResult:
    await task.wait_for_completion(interactive=interactive)
    await task.refresh()
    return RunResult(
        project_id=project.project_id,
        task_status=task.status.value if hasattr(task.status, "value") else str(task.status),
        summary=task.output_summary or "",
        properties=await properties_async(project.project_id),
    )


async def verify(crate: Path, prompt: str | None = None, *, name: str | None = None,
                 questions: bool = True, interactive: bool = True) -> RunResult:
    _require_sdk()
    prompt = prompt or (crate / "PROMPT.txt").read_text()
    project = await Project.create_from_directory(
        prompt=prompt,
        project_dir=str(crate),
        name=name or f"clawd/{crate.name}",
        agent_questions_setting=AgentQuestionsSetting.TIMEOUT_15_MIN if questions else AgentQuestionsSetting.DISABLED,
    )
    print(f"project: https://aristotle.harmonic.fun/projects/{project.project_id}?view=props")
    tasks, _ = await project.get_tasks(limit=1)
    return await _finish(project, tasks[0], interactive)


async def follow_up(project_id: str, prompt: str, interactive: bool = True) -> RunResult:
    """Continue a project. Starts a new task (uses credits) when the project is idle."""
    _require_sdk()
    project = await Project.from_id(project_id)
    task = await project.ask(prompt)
    return await _finish(project, task, interactive)


def fix_prompt(res: RunResult, propose_only: bool = True) -> str:
    names = ", ".join(str(p.get("name", p.get("id"))) for p in res.refuted) or "the refuted properties"
    if propose_only:
        return (f"{names} were refuted. Propose a minimal fix to src/lib.rs for each, without applying it, "
                "and explain which requirement each change restores.")
    return (f"{names} were refuted. Fix src/lib.rs, then re-verify every requirement in SPEC.md against the "
            "revised code. List every change in the summary, with a reproducer for anything still refuted.")


def resume_prompt(res: RunResult) -> str:
    return ("Continue from partial progress: finish verifying every requirement in SPEC.md still marked "
            "Unresolved, keeping results already proved.")


async def verify_until_clean(crate: Path, max_rounds: int = 2, apply_fixes: bool = False) -> RunResult:
    """verify -> (resume | fix) loop. Fixes are proposed only unless apply_fixes is set."""
    res = await verify(crate)
    for _ in range(max_rounds):
        if res.refuted:
            res = await follow_up(res.project_id, fix_prompt(res, propose_only=not apply_fixes))
            if not apply_fixes:
                break  # owner reviews the proposal before anything is applied
        elif res.unresolved or res.task_status in PARTIAL:
            res = await follow_up(res.project_id, resume_prompt(res))
        else:
            break
    return res


def run(coro):
    return asyncio.run(coro)
