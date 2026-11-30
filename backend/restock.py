"""Persist manually confirmed restock tasks in a local SQLite database."""
import json
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from pydantic import BaseModel, Field, StrictBool


class RestockConfirmation(BaseModel):
    request_id: str = Field(min_length=1, max_length=80, pattern=r"^[A-Za-z0-9_-]+$")
    shelf_id: int = Field(strict=True, gt=0)
    product: str = Field(min_length=1, max_length=64)
    counted_on_shelf: int = Field(strict=True, ge=0)
    available_in_backroom: int = Field(strict=True, ge=0)
    confirmed: StrictBool


class RequestIDConflict(Exception):
    pass


class NoRestockNeeded(Exception):
    pass


class TaskNotFound(Exception):
    pass


class CompletionConflict(Exception):
    pass


class RestockCompletion(BaseModel):
    confirmed: StrictBool
    completed_quantity: int = Field(strict=True, gt=0)
    note: str = Field(default="", max_length=500)


def ensure_schema(db):
    db.execute("""CREATE TABLE IF NOT EXISTS restock_tasks (
        request_id TEXT PRIMARY KEY, confirmation TEXT NOT NULL, task TEXT NOT NULL
    )""")
    db.execute("CREATE UNIQUE INDEX IF NOT EXISTS restock_task_id ON restock_tasks (json_extract(task, '$.task_id'))")


def save_task(db_path: Path, confirmation: RestockConfirmation, target: int) -> tuple[dict, bool]:
    payload = confirmation.model_dump()
    encoded = json.dumps(payload, sort_keys=True)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(db_path)) as db, db:
        ensure_schema(db)
        db.execute("BEGIN IMMEDIATE")
        row = db.execute(
            "SELECT confirmation, task FROM restock_tasks WHERE request_id = ?",
            (confirmation.request_id,),
        ).fetchone()
        if row:
            if row[0] != encoded:
                raise RequestIDConflict
            return json.loads(row[1]), False

        quantity = min(target - confirmation.counted_on_shelf, confirmation.available_in_backroom)
        if quantity <= 0:
            raise NoRestockNeeded
        task = {
            **payload,
            "task_id": uuid4().hex,
            "status": "pending",
            "target_visible_count": target,
            "restock_quantity": quantity,
            "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "mode": "demo",
        }
        db.execute(
            "INSERT INTO restock_tasks (request_id, confirmation, task) VALUES (?, ?, ?)",
            (confirmation.request_id, encoded, json.dumps(task)),
        )
        return task, True


def get_task(db_path: Path, task_id: str) -> dict:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(db_path)) as db, db:
        ensure_schema(db)
        row = db.execute("SELECT task FROM restock_tasks WHERE json_extract(task, '$.task_id') = ?", (task_id,)).fetchone()
        if row is None:
            raise TaskNotFound
        return json.loads(row[0])


def list_tasks(db_path: Path, status: str | None, limit: int, offset: int) -> dict:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(db_path)) as db, db:
        ensure_schema(db)
        where = " WHERE json_extract(task, '$.status') = ?" if status else ""
        params = (status,) if status else ()
        total = db.execute("SELECT COUNT(*) FROM restock_tasks" + where, params).fetchone()[0]
        rows = db.execute("SELECT task FROM restock_tasks" + where + " ORDER BY rowid DESC LIMIT ? OFFSET ?", (*params, limit, offset)).fetchall()
        return {"tasks": [json.loads(row[0]) for row in rows], "total": total, "limit": limit, "offset": offset}


def complete_task(db_path: Path, task_id: str, completion: RestockCompletion) -> dict:
    if not completion.confirmed:
        raise ValueError("Completion must be explicitly confirmed")
    db_path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(db_path)) as db, db:
        ensure_schema(db)
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT request_id, task FROM restock_tasks WHERE json_extract(task, '$.task_id') = ?", (task_id,)).fetchone()
        if row is None:
            raise TaskNotFound
        task = json.loads(row[1])
        if completion.completed_quantity != task["restock_quantity"]:
            raise CompletionConflict("仅支持全量完成登记，实际数量必须等于任务补货数量；部分完成请先人工处理。")
        if task["status"] == "completed":
            if task["completion_note"] != completion.note:
                raise CompletionConflict("任务已经登记完成，不能通过重试修改完成备注。")
            return task
        if task["status"] != "pending":
            raise CompletionConflict("当前任务状态不允许登记完成。")
        task.update(status="completed", completed_quantity=completion.completed_quantity,
                    completed_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
                    completion_note=completion.note, completion_source="manual_confirmation",
                    inventory_deducted=False, reinspection_status="not_performed")
        db.execute("UPDATE restock_tasks SET task = ? WHERE request_id = ?", (json.dumps(task), row[0]))
        return task
