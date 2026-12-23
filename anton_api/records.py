"""Runs, kept in a SQLite file so they survive a restart."""

from __future__ import annotations

import json
import sqlite3
import threading
import time
import uuid
from contextlib import closing
from pathlib import Path
from typing import Any


class RunStore:
    """One row per run. The proofs are kept apart from the rest, so listing runs stays cheap."""

    def __init__(self, path: Path) -> None:
        self._path = Path(path)
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        with self._lock, closing(self._connect()) as db, db:
            db.execute("""CREATE TABLE IF NOT EXISTS anton_runs (
                              id TEXT PRIMARY KEY, owner TEXT, bundle_id TEXT, status TEXT, created_at REAL,
                              body TEXT NOT NULL, proofs TEXT)""")
            db.execute("CREATE INDEX IF NOT EXISTS anton_runs_owner ON anton_runs(owner, created_at)")

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self._path, timeout=10)

    def create(self, owner: str, bundle_id: str, **fields: Any) -> dict:
        now = time.time()
        run = {"id": "r_" + uuid.uuid4().hex[:20], "owner": owner, "bundle_id": bundle_id, "status": "QUEUED", "created_at": now,
               "updated_at": now, **fields}
        with self._lock, closing(self._connect()) as db, db:
            db.execute("INSERT INTO anton_runs(id, owner, bundle_id, status, created_at, body) VALUES (?,?,?,?,?,?)",
                       (run["id"], owner, bundle_id, run["status"], now, json.dumps(run)))
        return run

    def update(self, run_id: str, *, proofs: dict | None = None, only_if: set[str] | frozenset[str] | None = None, **fields: Any) -> dict | None:
        """The run after the change, or None when it is gone or, with `only_if`, is in another status by now."""
        with self._lock, closing(self._connect()) as db, db:
            row = db.execute("SELECT body FROM anton_runs WHERE id = ?", (run_id,)).fetchone()
            if row is None:
                return None
            run = json.loads(row[0])
            if only_if is not None and run["status"] not in only_if:
                return None
            run.update(fields, updated_at=time.time())
            db.execute("UPDATE anton_runs SET status = ?, body = ?, proofs = COALESCE(?, proofs) WHERE id = ?",
                       (run["status"], json.dumps(run), json.dumps(proofs) if proofs is not None else None, run_id))
        return run

    def get(self, run_id: str) -> dict | None:
        with self._lock, closing(self._connect()) as db:
            row = db.execute("SELECT body FROM anton_runs WHERE id = ?", (run_id,)).fetchone()
        return json.loads(row[0]) if row else None

    def proofs(self, run_id: str) -> dict[str, str]:
        with self._lock, closing(self._connect()) as db:
            row = db.execute("SELECT proofs FROM anton_runs WHERE id = ?", (run_id,)).fetchone()
        return json.loads(row[0]) if row and row[0] else {}

    def list(self, owner: str | None = None, bundle_id: str | None = None, statuses: set[str] | frozenset[str] | None = None,
             limit: int = 100) -> list[dict]:
        """Newest first. Every filter applies before the limit."""
        where, args = ["1 = 1"], []
        for column, value in (("owner", owner), ("bundle_id", bundle_id)):
            if value is not None:
                where.append(f"{column} = ?")
                args.append(value)
        if statuses is not None:
            where.append(f"status IN ({','.join('?' * len(statuses))})")
            args += sorted(statuses)
        with self._lock, closing(self._connect()) as db:
            rows = db.execute(f"SELECT body FROM anton_runs WHERE {' AND '.join(where)} ORDER BY created_at DESC LIMIT ?", (*args, limit)).fetchall()
        return [json.loads(r[0]) for r in rows]
