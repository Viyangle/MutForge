"""API tests for the FastAPI Trace & Benchmark observability server."""

from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

from mutforge.protocol.models import AgentProfile, EventType, Phase, RunSummary
from mutforge.server.app import create_app
from mutforge.storage.store import SQLiteRunStore


def test_server_endpoints_and_web_ui(tmp_path: Path) -> None:
    db_path = tmp_path / "trace.db"
    eval_dir = tmp_path / "eval"
    eval_dir.mkdir()

    store = SQLiteRunStore(db_path)
    store.create_run(
        run_id="run_test01",
        task_id="a01",
        title="TTL LRU Cache",
        profile="mutforge",
        model="deepseek-chat",
        workspace_dir=str(tmp_path),
    )
    store.append_event("run_test01", 1, Phase.PLAN, EventType.PHASE_CHANGED, {"from": "init", "to": "plan"})
    store.append_event(
        "run_test01",
        2,
        Phase.MUTATION_GATE,
        EventType.MUTATION_RESULT,
        {"total_mutants": 4, "killed": 3, "survived": 1, "mutation_score": 0.75, "mutants": []},
    )
    store.finish_run(
        RunSummary(
            run_id="run_test01",
            task_id="a01",
            profile=AgentProfile.MUTFORGE,
            model="deepseek-chat",
            status="completed",
            final_phase=Phase.COMPLETED,
            tests_passed=True,
            initial_mutation_score=0.75,
            final_mutation_score=1.0,
        )
    )

    (eval_dir / "eval_results.json").write_text(
        json.dumps({"model": "mock", "profiles": ["mutforge"], "aggregates": [], "records": []}),
        encoding="utf-8",
    )

    app = create_app(db_path=db_path, eval_dir=eval_dir)
    client = TestClient(app)

    r_home = client.get("/")
    assert r_home.status_code == 200
    assert "MutForge Observability Console" in r_home.text

    r_health = client.get("/api/health")
    assert r_health.status_code == 200
    assert r_health.json()["status"] == "ok"

    r_runs = client.get("/api/runs")
    assert r_runs.status_code == 200
    assert len(r_runs.json()["runs"]) == 1

    r_detail = client.get("/api/runs/run_test01")
    assert r_detail.status_code == 200
    detail = r_detail.json()
    assert detail["run"]["run_id"] == "run_test01"
    assert len(detail["mutation_passes"]) == 1
    assert detail["phases_visited"] == ["plan"]

    r_eval = client.get("/api/eval/latest")
    assert r_eval.status_code == 200
    assert r_eval.json()["available"] is True
