"""Optimistic concurrency contract, SQLite and DynamoDB implementations.

All production state mutations use conditional writes; payload is opaque JSON.
The image worker uses a sparse due-time GSI rather than scanning the table.
"""
from __future__ import annotations
import json
from contextlib import contextmanager
import sqlite3
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol
from .common import ApiError, canonical

@dataclass(frozen=True)
class Record:
    version: int
    data: dict

class Conflict(Exception):
    pass

class Store(Protocol):
    def get(self, key: str) -> Record | None: ...
    def put(self, key: str, data: dict, expected: int | None) -> Record: ...
    def delete(self, key: str, expected: int) -> None: ...
    def due_jobs(self, now: int, limit: int) -> list[str]: ...

def due(key, data):
    if key.startswith("job:") and data.get("state") in {"pending", "running"}:
        return int(data["due"])
    return None

class SQLiteStore:
    def __init__(self, path):
        self.path = str(path)
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        with self._conn() as conn:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("CREATE TABLE IF NOT EXISTS records(k TEXT PRIMARY KEY, v INTEGER NOT NULL, payload TEXT NOT NULL, due INTEGER)")
            conn.execute("CREATE INDEX IF NOT EXISTS due_idx ON records(due) WHERE due IS NOT NULL")

    @contextmanager
    def _conn(self):
        conn=sqlite3.connect(self.path,timeout=5,isolation_level=None)
        try:
            yield conn
        finally:
            conn.close()

    def get(self, key):
        with self._conn() as conn:
            row = conn.execute("SELECT v,payload FROM records WHERE k=?", (key,)).fetchone()
        return Record(row[0], json.loads(row[1])) if row else None

    def put(self, key, data, expected):
        payload = canonical(data)
        if len(payload.encode()) > 300_000:
            raise ApiError(413, "record_too_large")
        new = 1 if expected is None else expected + 1
        with self._conn() as conn:
            if expected is None:
                cur = conn.execute("INSERT OR IGNORE INTO records VALUES (?,?,?,?)",
                                   (key, new, payload, due(key, data)))
            else:
                cur = conn.execute("UPDATE records SET v=?,payload=?,due=? WHERE k=? AND v=?",
                                   (new, payload, due(key, data), key, expected))
            if cur.rowcount != 1:
                raise Conflict()
        return Record(new, json.loads(payload))

    def delete(self, key, expected):
        with self._conn() as conn:
            if conn.execute("DELETE FROM records WHERE k=? AND v=?", (key, expected)).rowcount != 1:
                raise Conflict()

    def due_jobs(self, now, limit):
        with self._conn() as conn:
            return [r[0] for r in conn.execute(
                "SELECT k FROM records WHERE due<=? ORDER BY due,k LIMIT ?", (now, limit))]

class DynamoStore:
    def __init__(self, table, client):
        self.table, self.client = table, client

    @staticmethod
    def _conflict(exc):
        if getattr(exc, "response", {}).get("Error", {}).get("Code") == "ConditionalCheckFailedException":
            raise Conflict() from None
        raise exc

    def get(self, key):
        item = self.client.get_item(TableName=self.table, Key={"pk": {"S": key}},
                                    ConsistentRead=True).get("Item")
        return Record(int(item["version"]["N"]), json.loads(item["payload"]["S"])) if item else None

    def put(self, key, data, expected):
        payload = canonical(data)
        if len(payload.encode()) > 300_000:
            raise ApiError(413, "record_too_large")
        new = 1 if expected is None else expected + 1
        item = {"pk": {"S": key}, "version": {"N": str(new)}, "payload": {"S": payload}}
        dt = due(key, data)
        if dt is not None:
            item.update({"work": {"S": "image"}, "due": {"N": str(dt)}})
        args = {"TableName": self.table, "Item": item,
                "ConditionExpression": "attribute_not_exists(pk)" if expected is None else "#v = :v"}
        if expected is not None:
            args.update(ExpressionAttributeNames={"#v": "version"},
                        ExpressionAttributeValues={":v": {"N": str(expected)}})
        try:
            self.client.put_item(**args)
        except Exception as exc:
            self._conflict(exc)
        return Record(new, json.loads(payload))

    def delete(self, key, expected):
        try:
            self.client.delete_item(TableName=self.table, Key={"pk": {"S": key}},
                ConditionExpression="#v = :v", ExpressionAttributeNames={"#v": "version"},
                ExpressionAttributeValues={":v": {"N": str(expected)}})
        except Exception as exc:
            self._conflict(exc)

    def due_jobs(self, now, limit):
        result = self.client.query(TableName=self.table, IndexName="DueJobs",
            KeyConditionExpression="#w = :w AND #d <= :d",
            ExpressionAttributeNames={"#w": "work", "#d": "due"},
            ExpressionAttributeValues={":w": {"S": "image"}, ":d": {"N": str(now)}},
            ProjectionExpression="pk", Limit=limit)
        return [i["pk"]["S"] for i in result.get("Items", [])]

def mutate(store, key, fn, retries=6):
    """The callback must be pure: it can run again on a write conflict."""
    for _ in range(retries):
        old = store.get(key)
        new = fn(old.data if old else None)
        try:
            return store.put(key, new, old.version if old else None)
        except Conflict:
            continue
    raise ApiError(409, "concurrent_update")

def rate_limit(store, who, limit, clock=time.time):
    minute = int(clock()) // 60
    def update(old):
        count = old["count"] if old and old["minute"] == minute else 0
        if count >= limit:
            raise ApiError(429, "rate_limited")
        return {"minute": minute, "count": count + 1}
    mutate(store, f"rate:{who}", update)
