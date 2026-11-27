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


def save_task(db_path: Path, confirmation: RestockConfirmation, target: int) -> tuple[dict, bool]:
    payload = confirmation.model_dump()
    encoded = json.dumps(payload, sort_keys=True)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(db_path)) as db, db:
        db.execute(
            """CREATE TABLE IF NOT EXISTS restock_tasks (
                request_id TEXT PRIMARY KEY,
                confirmation TEXT NOT NULL,
                task TEXT NOT NULL
            )"""
        )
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
