"""Append-only SQLite event store for durable execution trace and replay."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

from mutforge.protocol.models import EventType, Phase, RunEvent, RunSummary, utc_now


class SQLiteRunStore:
    """Stores run summaries and ordered execution events in SQLite (WAL mode)."""

    def __init__(self, db_path: str | Path) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        return conn

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS runs (
                    run_id TEXT PRIMARY KEY,
                    task_id TEXT NOT NULL,
                    title TEXT NOT NULL,
                    profile TEXT NOT NULL,
                    model TEXT NOT NULL,
                    workspace_dir TEXT NOT NULL,
                    status TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    finished_at TEXT,
                    summary_json TEXT
                );

                CREATE TABLE IF NOT EXISTS events (
                    event_id TEXT PRIMARY KEY,
                    run_id TEXT NOT NULL,
                    seq INTEGER NOT NULL,
                    timestamp TEXT NOT NULL,
                    phase TEXT NOT NULL,
                    event_type TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    FOREIGN KEY (run_id) REFERENCES runs(run_id)
                );

                CREATE INDEX IF NOT EXISTS idx_events_run_seq ON events(run_id, seq);
                """
            )

    def create_run(
        self,
        run_id: str,
        task_id: str,
        title: str,
        profile: str,
        model: str,
        workspace_dir: str,
    ) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO runs (run_id, task_id, title, profile, model, workspace_dir, status, created_at)
                VALUES (?, ?, ?, ?, ?, ?, 'running', ?)
                """,
                (run_id, task_id, title, profile, model, workspace_dir, utc_now().isoformat()),
            )

    def append_event(
        self,
        run_id: str,
        seq: int,
        phase: Phase,
        event_type: EventType,
        payload: dict[str, Any] | None = None,
    ) -> RunEvent:
        event = RunEvent(
            run_id=run_id,
            seq=seq,
            phase=phase,
            event_type=event_type,
            payload=payload or {},
        )
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO events (event_id, run_id, seq, timestamp, phase, event_type, payload_json)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    event.event_id,
                    event.run_id,
                    event.seq,
                    event.timestamp.isoformat(),
                    event.phase.value,
                    event.event_type.value,
                    json.dumps(event.payload, ensure_ascii=False, default=str),
                ),
            )
        return event

    def finish_run(self, summary: RunSummary) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE runs
                SET status = ?, finished_at = ?, summary_json = ?
                WHERE run_id = ?
                """,
                (
                    summary.status,
                    utc_now().isoformat(),
                    summary.model_dump_json(),
                    summary.run_id,
                ),
            )

    def get_run(self, run_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM runs WHERE run_id = ?", (run_id,)).fetchone()
        if row is None:
            return None
        result = dict(row)
        if result.get("summary_json"):
            result["summary"] = json.loads(result["summary_json"])
        else:
            result["summary"] = None
        return result

    def list_runs(self, limit: int = 50) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM runs ORDER BY created_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
        runs: list[dict[str, Any]] = []
        for row in rows:
            item = dict(row)
            item["summary"] = json.loads(item["summary_json"]) if item.get("summary_json") else None
            runs.append(item)
        return runs

    def get_events(self, run_id: str) -> list[RunEvent]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM events WHERE run_id = ? ORDER BY seq ASC",
                (run_id,),
            ).fetchall()
        events: list[RunEvent] = []
        for row in rows:
            events.append(
                RunEvent(
                    event_id=row["event_id"],
                    run_id=row["run_id"],
                    seq=row["seq"],
                    timestamp=row["timestamp"],
                    phase=Phase(row["phase"]),
                    event_type=EventType(row["event_type"]),
                    payload=json.loads(row["payload_json"]),
                )
            )
        return events
