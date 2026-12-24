"""FastAPI server exposing SQLite event traces, mutation diffs, and ablation eval results."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse

from mutforge.protocol.models import EventType
from mutforge.storage.store import SQLiteRunStore


def _default_web_root() -> Path:
    # Works both from source checkout (repo/web) and editable install
    candidates = [
        Path.cwd() / "web",
        Path(__file__).resolve().parents[3] / "web",
    ]
    for path in candidates:
        if (path / "index.html").exists():
            return path
    return candidates[-1]


def create_app(
    db_path: str | Path = ".mutforge/runs.db",
    eval_dir: str | Path = "runs/eval",
    web_dir: str | Path | None = None,
) -> FastAPI:
    store = SQLiteRunStore(db_path)
    eval_root = Path(eval_dir)
    web_root = Path(web_dir) if web_dir else _default_web_root()

    app = FastAPI(title="MutForge Trace & Eval Console", version="0.1.0")

    @app.get("/", response_class=HTMLResponse)
    def index() -> HTMLResponse:
        index_file = web_root / "index.html"
        if not index_file.exists():
            return HTMLResponse("<h1>MutForge Web UI not found</h1>", status_code=404)
        return HTMLResponse(index_file.read_text(encoding="utf-8"))

    @app.get("/api/health")
    def health() -> dict[str, Any]:
        return {"status": "ok", "db_path": str(store.db_path)}

    @app.get("/api/runs")
    def list_runs(limit: int = 50) -> dict[str, Any]:
        return {"runs": store.list_runs(limit=limit)}

    @app.get("/api/runs/{run_id}")
    def get_run_detail(run_id: str) -> dict[str, Any]:
        run = store.get_run(run_id)
        if run is None:
            raise HTTPException(status_code=404, detail=f"Run not found: {run_id}")
        events = store.get_events(run_id)
        serialized_events = [e.model_dump(mode="json") for e in events]
        mutation_passes = [
            e.payload for e in events if e.event_type == EventType.MUTATION_RESULT
        ]
        phases_visited: list[str] = []
        for e in events:
            if e.event_type == EventType.PHASE_CHANGED:
                to_p = str(e.payload.get("to") or e.phase.value)
                phases_visited.append(to_p)
        return {
            "run": run,
            "events": serialized_events,
            "mutation_passes": mutation_passes,
            "phases_visited": phases_visited,
        }

    @app.get("/api/eval/latest")
    def get_latest_eval() -> dict[str, Any]:
        results_file = eval_root / "eval_results.json"
        if not results_file.exists():
            return {"available": False, "path": str(results_file)}
        data = json.loads(results_file.read_text(encoding="utf-8"))
        return {"available": True, "data": data}

    return app
