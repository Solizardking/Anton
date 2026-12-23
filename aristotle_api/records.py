"""Persistent run records: intent, project, cap, status, verbatim verdict.

Local default is a SQLite file under the app data dir. When ARISTOTLE_RUNS_TABLE is
set, records are stored in that DynamoDB table instead (on-demand table created by
the SAM stack). Values of API keys are never written.
"""

from __future__ import annotations

import json
import sqlite3
import threading
import time
import uuid
from pathlib import Path
from typing import Any


def _now() -> float:
    return time.time()


def new_id() -> str:
    return uuid.uuid4().hex


class RunStore:
    def __init__(self, path: Path | None = None, *, table: str | None = None, region: str | None = None) -> None:
        self.table = (table or "").strip() or None
        self.region = region
        self._lock = threading.Lock()
        self._path = Path(path) if path is not None else None
        if self.table:
            self._ddb = None  # lazy
        else:
            if self._path is None:
                raise ValueError("RunStore needs a sqlite path or a DynamoDB table name")
            self._path.parent.mkdir(parents=True, exist_ok=True)
            with self._connect() as db:
                db.execute(
                    """CREATE TABLE IF NOT EXISTS runs (
                           record_id TEXT PRIMARY KEY,
                           project_id TEXT,
                           updated_at REAL,
                           body TEXT NOT NULL
                       )"""
                )
                db.execute("CREATE INDEX IF NOT EXISTS runs_project ON runs(project_id)")
                db.commit()

    def _connect(self) -> sqlite3.Connection:
        db = sqlite3.connect(self._path, check_same_thread=False)
        db.row_factory = sqlite3.Row
        return db

    def _ddb_table(self):
        if self._ddb is None:
            import boto3  # type: ignore

            kwargs = {}
            if self.region:
                kwargs["region_name"] = self.region
            self._ddb = boto3.resource("dynamodb", **kwargs).Table(self.table)
        return self._ddb

    def create(self, record: dict[str, Any]) -> dict[str, Any]:
        rec = dict(record)
        rec.setdefault("record_id", new_id())
        rec.setdefault("created_at", _now())
        rec["updated_at"] = rec["created_at"]
        self._put(rec)
        return rec

    def update(self, record_id: str, **fields: Any) -> dict[str, Any]:
        rec = self.get(record_id)
        if rec is None:
            raise KeyError(record_id)
        rec.update(fields)
        rec["updated_at"] = _now()
        self._put(rec)
        return rec

    def update_by_project(self, project_id: str, **fields: Any) -> list[dict[str, Any]]:
        out = []
        for rec in self.list_by_project(project_id):
            rec.update(fields)
            rec["updated_at"] = _now()
            self._put(rec)
            out.append(rec)
        return out

    def get(self, record_id: str) -> dict[str, Any] | None:
        if self.table:
            resp = self._ddb_table().get_item(Key={"record_id": record_id})
            item = resp.get("Item")
            return _from_item(item) if item else None
        with self._lock, self._connect() as db:
            row = db.execute("SELECT body FROM runs WHERE record_id = ?", (record_id,)).fetchone()
        return json.loads(row["body"]) if row else None

    def list_by_project(self, project_id: str) -> list[dict[str, Any]]:
        if self.table:
            resp = self._ddb_table().query(
                IndexName="project_id-index",
                KeyConditionExpression="project_id = :p",
                ExpressionAttributeValues={":p": project_id},
            )
            recs = [_from_item(i) for i in resp.get("Items", [])]
            recs.sort(key=lambda r: r.get("updated_at") or 0, reverse=True)
            return recs
        with self._lock, self._connect() as db:
            rows = db.execute(
                "SELECT body FROM runs WHERE project_id = ? ORDER BY updated_at DESC",
                (project_id,),
            ).fetchall()
        return [json.loads(r["body"]) for r in rows]

    def list(self, limit: int = 100, user_id: str | None = None) -> list[dict[str, Any]]:
        """Newest first. With user_id, only that user's records (filtered before the limit)."""
        if self.table:
            recs, kwargs = [], {}
            while True:
                resp = self._ddb_table().scan(**kwargs)
                recs += [_from_item(i) for i in resp.get("Items", [])]
                if not resp.get("LastEvaluatedKey"):
                    break
                kwargs = {"ExclusiveStartKey": resp["LastEvaluatedKey"]}
            if user_id is not None:
                recs = [r for r in recs if r.get("dynamic_user_id") == user_id]
            recs.sort(key=lambda r: r.get("updated_at") or 0, reverse=True)
            return recs[:limit]
        with self._lock, self._connect() as db:
            rows = db.execute(
                "SELECT body FROM runs WHERE ?1 IS NULL OR json_extract(body, '$.dynamic_user_id') = ?1 "
                "ORDER BY updated_at DESC LIMIT ?2", (user_id, limit)
            ).fetchall()
        return [json.loads(r["body"]) for r in rows]

    def _put(self, rec: dict[str, Any]) -> None:
        if self.table:
            self._ddb_table().put_item(Item=_to_item(rec))
            return
        body = json.dumps(rec, ensure_ascii=False)
        with self._lock, self._connect() as db:
            db.execute(
                "INSERT OR REPLACE INTO runs(record_id, project_id, updated_at, body) VALUES (?, ?, ?, ?)",
                (rec["record_id"], rec.get("project_id") or "", rec.get("updated_at") or _now(), body),
            )
            db.commit()


def _to_item(rec: dict[str, Any]) -> dict[str, Any]:
    return {
        "record_id": rec["record_id"],
        "project_id": rec.get("project_id") or "",
        "updated_at": str(rec.get("updated_at") or _now()),
        "body": json.dumps(rec, ensure_ascii=False),
    }


def _from_item(item: dict[str, Any]) -> dict[str, Any]:
    return json.loads(item["body"])
