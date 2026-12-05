"""Per-run credit cap: cancel the run once it has spent its cap (default on).

Spend is measured as the drop in the organization's balance since the run started, polled every
`poll_seconds`. That is an upper bound when other runs share the organization, so the watcher errs toward
canceling early. Overshoot of up to one poll interval of spend is possible. If the balance becomes
unreadable, the watcher cancels (fail closed).
"""

from __future__ import annotations

import asyncio
import logging
import time

from .gateway import TERMINAL, PaymentRequired

log = logging.getLogger("aristotle_api.capwatch")


class CapWatcher:
    def __init__(self, gateway, poll_seconds: float = 15.0, on_update=None) -> None:
        self.gw = gateway
        self.poll = poll_seconds
        self.on_update = on_update
        self.runs: dict[str, dict] = {}
        self._tasks: dict[str, asyncio.Task] = {}

    def state(self, project_id: str) -> dict | None:
        return self.runs.get(project_id)

    def all(self) -> list[dict]:
        return list(self.runs.values())

    def start(self, project_id: str, task_id: str | None, cap_credits: float, baseline_small: int,
              small_per_credit: int, cancel_at_cap: bool) -> dict:
        st = {"project_id": project_id, "task_id": task_id, "cap_credits": cap_credits,
              "cancel_at_cap": cancel_at_cap, "baseline_small": baseline_small,
              "small_per_credit": small_per_credit, "spent_credits": 0.0, "state": "watching",
              "started_at": time.time(), "events": []}
        self.runs[project_id] = st
        old = self._tasks.pop(project_id, None)
        if old:
            old.cancel()
        self._tasks[project_id] = asyncio.get_running_loop().create_task(self._loop(st))
        return st

    async def check_once(self, st: dict) -> bool:
        """One poll. Returns True when watching should stop."""
        pid = st["project_id"]
        try:
            tasks = await self.gw.list_tasks(pid)
            status = tasks[0]["status"] if tasks else None
        except Exception as e:  # noqa: BLE001
            status = None
            st["events"].append({"t": time.time(), "msg": f"status read failed: {type(e).__name__}"})
        try:
            bal = await self.gw.balance()
            spent = max(0, st["baseline_small"] - int(bal["small_credits"])) / st["small_per_credit"]
            st["spent_credits"] = spent
        except PaymentRequired:
            st["state"] = "halted_402"
            await self._notify(st)
            return True
        except Exception as e:  # noqa: BLE001
            st["events"].append({"t": time.time(), "msg": f"balance unreadable: {type(e).__name__}"})
            if st["cancel_at_cap"] and status not in TERMINAL:
                await self._cancel(st, "balance unreadable (fail closed)")
                return True
            return False
        if status in TERMINAL:
            st["state"] = f"finished:{status}"
            await self._notify(st)
            return True
        if st["cancel_at_cap"] and spent >= st["cap_credits"]:
            await self._cancel(st, f"spent {spent:.2f} >= cap {st['cap_credits']}")
            return True
        return False

    async def _cancel(self, st: dict, why: str) -> None:
        try:
            await self.gw.cancel(st["project_id"])
            st["state"] = "canceled_at_cap"
        except Exception as e:  # noqa: BLE001
            st["state"] = "cancel_failed"
            why += f"; cancel failed: {type(e).__name__}"
        st["events"].append({"t": time.time(), "msg": why})
        log.warning("cap watcher %s: %s", st["project_id"], why)
        await self._notify(st)

    async def _loop(self, st: dict) -> None:
        try:
            while True:
                if await self.check_once(st):
                    return
                await asyncio.sleep(self.poll)
        except asyncio.CancelledError:
            st["state"] = "stopped"
            raise

    async def shutdown(self) -> None:
        for t in self._tasks.values():
            t.cancel()
        self._tasks.clear()

    async def _notify(self, st: dict) -> None:
        if not self.on_update:
            return
        res = self.on_update(st)
        if asyncio.iscoroutine(res):
            await res
