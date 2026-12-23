"""Runs jobs in the background, so a proof can take as long as it takes and the page can be closed meanwhile.

There are two kinds: "prove" (see anton.engine) and "draft" (see anton.leandraft). Each has one worker thread, because
the prover does one job at a time anyway. A run that was queued or running when the server stopped starts over.
"""

from __future__ import annotations

import logging
import queue
import threading
import time
from collections import deque

from anton import engine, leandraft, llm
from anton.prover import ProverClient, ProverError
from anton.verdicts import ACTIVE

from .bundles import BundleError, BundleStore
from .records import RunStore
from .redact import redact

log = logging.getLogger("anton_api")
KINDS = ("prove", "draft")
MAX_STARTS = 3
CHANGED = "The project changed after this run was started. Start a new one."


class Runner:
    def __init__(self, store: RunStore, bundles: BundleStore, prover: ProverClient, clef=None, complete=None) -> None:
        self.store, self.bundles, self.prover, self.clef, self.complete = store, bundles, prover, clef, complete
        self._queues: dict[str, queue.Queue] = {k: queue.Queue() for k in KINDS}
        self._cancel: set[str] = set()
        self._logs: dict[str, deque] = {}
        self._threads: list[threading.Thread] = []
        self.closing = False

    # ---- life cycle
    def start(self) -> None:
        for run in reversed(self.store.list(statuses=ACTIVE, limit=1000)):
            self.store.update(run["id"], status="QUEUED")
            self._queues[run["kind"]].put(run["id"])
        for kind in KINDS:
            t = threading.Thread(target=self._work, args=(kind,), name=f"anton-{kind}", daemon=True)
            t.start()
            self._threads.append(t)

    def close(self) -> None:
        self.closing = True
        for q in self._queues.values():
            q.put(None)
        for t in self._threads:
            t.join(timeout=3)

    # ---- called by the API
    def submit(self, kind: str, owner: str, bundle_id: str, **fields) -> dict:
        run = self.store.create(owner, bundle_id, kind=kind, content_hash=self.bundles.content_hash(bundle_id), starts=0, **fields)
        self._queues[kind].put(run["id"])
        return run

    def cancel(self, run_id: str) -> dict | None:
        self._cancel.add(run_id)
        return self.store.update(run_id, only_if={"QUEUED"}, status="CANCELED", finished_at=time.time()) or self.store.get(run_id)

    def log(self, run: dict) -> list[dict]:
        live = self._logs.get(run["id"])
        return list(live) if live is not None else run.get("log") or []

    # ---- the workers
    def _work(self, kind: str) -> None:
        while True:
            run_id = self._queues[kind].get()
            if run_id is None or self.closing:
                return
            try:
                self._one(run_id)
            except Exception:  # noqa: BLE001 - a bad run must not stop the ones after it
                log.exception("run %s", run_id)

    def _one(self, run_id: str) -> None:
        run = self.store.get(run_id)
        if run is None or run["status"] != "QUEUED":
            return
        if run["starts"] >= MAX_STARTS:
            self.store.update(run_id, status="FAILED", finished_at=time.time(), error="The server restarted during this run too many times.")
            return
        run = self.store.update(run_id, only_if={"QUEUED"}, status="RUNNING", started_at=time.time(), starts=run["starts"] + 1)
        if run is None:
            return
        lines = self._logs[run_id] = deque(maxlen=200)

        def say(text: str) -> None:
            text = redact(text.strip())
            if text and not (lines and lines[-1]["text"] == text):
                lines.append({"t": time.time(), "text": text})

        def stop() -> bool:
            return self.closing or run_id in self._cancel

        try:
            end = (self._prove if run["kind"] == "prove" else self._draft)(run, say, stop)
        except engine.Stopped:
            if self.closing:
                return  # still RUNNING in the store, so the next start picks it up again
            end = {"status": "CANCELED"}
        except (ProverError, BundleError, leandraft.DraftError, llm.LLMError) as e:
            end = {"status": "FAILED", "error": redact(str(e))}
        except Exception as e:  # noqa: BLE001
            log.exception("run %s failed", run_id)
            end = {"status": "FAILED", "error": f"Something went wrong on the server ({type(e).__name__})."}
        self.store.update(run_id, finished_at=time.time(), log=list(lines), **end)
        self._cancel.discard(run_id)
        self._logs.pop(run_id, None)

    def _prove(self, run: dict, say, stop) -> dict:
        bid = run["bundle_id"]
        if self.bundles.content_hash(bid) != run["content_hash"]:
            return {"status": "FAILED", "error": CHANGED}
        res = engine.run(self.bundles.lean_sources(bid), self.prover, [r["name"] for r in run["rules"]], self.bundles.files_dir(bid),
                         say, stop, lambda report: self.store.update(run["id"], **{k: v for k, v in report.items() if k != "proofs"}))
        proofs = res.pop("proofs")
        applied = False
        if proofs:
            try:
                applied = self.bundles.apply_proofs(bid, proofs, run["content_hash"])
            except (BundleError, OSError):
                pass  # deleted meanwhile; the run keeps its own copy
            say("The new proofs are in your project." if applied else "The project changed meanwhile, so the new proofs are only in this run.")
        return {"status": "COMPLETE", **res, "proofs": proofs, "applied": applied, "suggestion": self._suggest(res)}

    def _suggest(self, res: dict) -> dict | None:
        """One line of advice from Clef about what is still open. Never affects a status."""
        unresolved = [p for p in res["properties"] if p["status"] != "PROVED"]
        if not unresolved or self.clef is None:
            return None
        try:
            return self.clef.next_step(res["summary"]["proved"], unresolved)
        except Exception as e:  # noqa: BLE001 - advice is optional
            log.warning("clef: %s", type(e).__name__)
            return None

    def _draft(self, run: dict, say, stop) -> dict:
        bid = run["bundle_id"]
        if self.bundles.content_hash(bid) != run["content_hash"]:
            return {"status": "FAILED", "error": CHANGED}

        def check(source: str) -> list[str] | None:
            if not self.prover.ready:
                return None
            try:
                v = self.prover.verify(source, None, leandraft.PATH, say=say, stop=stop)
            except ProverError as e:
                say(f"Could not check the draft: {e}")
                return None
            return [] if v.get("build_ok") else [str(e) for e in v.get("errors") or ["it does not build"]]

        draft = leandraft.draft(self.bundles.text_sources(bid), self.bundles.read_text(bid, "SPEC.md") or "",
                                [r["name"] for r in run["rules"]], check, say=say, complete=self.complete)
        if stop():
            raise engine.Stopped
        if self.bundles.content_hash(bid) != run["content_hash"]:
            return {"status": "FAILED", "error": CHANGED}
        self.bundles.write_lean(bid, draft["path"], draft.pop("source"))
        say("The draft is ready for you to read.")
        return {"status": "COMPLETE", "draft": draft}
