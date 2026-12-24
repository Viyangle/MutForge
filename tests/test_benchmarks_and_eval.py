"""Tests validating all benchmark tasks, Track B bug authenticity, eval harness, and charts."""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any

from mutforge.eval.harness import BenchmarkRunner, BenchmarkTask, load_benchmark_tasks
from mutforge.llm.provider import MockLLMProvider
from mutforge.protocol.models import AgentProfile, LLMResponse, RunConfig, TaskMode, ToolCallRequest
from mutforge.sandbox.runner import LocalSubprocessSandbox
from mutforge.storage.store import SQLiteRunStore

BENCHMARKS_ROOT = Path(__file__).resolve().parents[1] / "benchmarks"


def test_all_benchmarks_load_cleanly() -> None:
    tasks = load_benchmark_tasks(BENCHMARKS_ROOT)
    assert len(tasks) == 18
    track_a = [t for t in tasks if t.track == "track_a"]
    track_b = [t for t in tasks if t.track == "track_b"]
    assert len(track_a) == 11
    assert len(track_b) == 7
    for task in tasks:
        assert Path(task.workspace_dir).is_dir()
        assert Path(task.hidden_tests_dir).is_dir()
        assert list(Path(task.hidden_tests_dir).glob("test_*.py"))


def test_track_b_starters_pass_basic_tests_and_fail_hidden_tests(tmp_path: Path) -> None:
    """Guarantees every Track B bugfix task has green starter tests and failing hidden tests."""
    sandbox = LocalSubprocessSandbox()
    track_b = load_benchmark_tasks(BENCHMARKS_ROOT, track="track_b")
    for task in track_b:
        work = tmp_path / task.task_id
        shutil.copytree(task.workspace_dir, work)
        basic_res = sandbox.run_pytest(work, args=["-m", "pytest", "-q", "--tb=no"])
        assert basic_res.passed, f"{task.task_id} starter basic tests should pass"

        hidden_dst = work / "__hidden__"
        shutil.copytree(task.hidden_tests_dir, hidden_dst)
        hidden_res = sandbox.run_pytest(work, args=["-m", "pytest", "-q", "--tb=no", "__hidden__"])
        assert not hidden_res.passed, f"{task.task_id} hidden tests should fail on buggy starter"


def test_eval_harness_runs_ablation_and_generates_report_and_charts(tmp_path: Path) -> None:
    # Build a tiny self-contained benchmark task where standard_dtf ships an off-by-one bug
    # and mutforge catches + fixes it during co-evolution!
    task_root = tmp_path / "mini_bench"
    ws_dir = task_root / "workspace"
    hidden_dir = task_root / "hidden_tests"
    ws_dir.mkdir(parents=True)
    hidden_dir.mkdir(parents=True)
    (ws_dir / "gate.py").write_text("def allow(n: int) -> bool:\n    raise NotImplementedError\n", encoding="utf-8")
    (hidden_dir / "test_hidden_gate.py").write_text(
        "from gate import allow\n\ndef test_boundary():\n    assert allow(10) is True\n    assert allow(9) is False\n",
        encoding="utf-8",
    )

    task = BenchmarkTask(
        task_id="mini_gate",
        track="track_a",
        mode=TaskMode.FEATURE,
        title="Threshold gate",
        description="Return True iff n >= 10.",
        target_files=["gate.py"],
        workspace_dir=str(ws_dir),
        hidden_tests_dir=str(hidden_dir),
    )

    def make_mock() -> MockLLMProvider:
        st = {"impl": False, "test": False, "co": False}

        def handler(messages: list[dict[str, Any]], _tools: Any) -> LLMResponse:
            sys_msg = messages[0]["content"]
            if "CURRENT PHASE: PLAN" in sys_msg:
                return LLMResponse(content='{"summary": "allow n >= 10", "target_files": ["gate.py"]}')
            if "CURRENT PHASE: IMPLEMENT" in sys_msg:
                if not st["impl"]:
                    st["impl"] = True
                    return LLMResponse(
                        tool_calls=[
                            ToolCallRequest(
                                name="write_file",
                                arguments={
                                    "path": "gate.py",
                                    "content": "def allow(n: int) -> bool:\n    if n > 10:\n        return True\n    return False\n",
                                },
                            )
                        ]
                    )
                return LLMResponse(content="Done.")
            if "CURRENT PHASE: TEST_GEN" in sys_msg:
                if not st["test"]:
                    st["test"] = True
                    return LLMResponse(
                        tool_calls=[
                            ToolCallRequest(
                                name="write_file",
                                arguments={
                                    "path": "test_gate.py",
                                    "content": "from gate import allow\n\ndef test_basic():\n    assert allow(5) is False\n    assert allow(15) is True\n",
                                },
                            )
                        ]
                    )
                return LLMResponse(content="Done.")
            if "CURRENT PHASE: MUTATION-GUIDED CO-EVOLUTION" in sys_msg:
                if not st["co"]:
                    st["co"] = True
                    return LLMResponse(
                        tool_calls=[
                            ToolCallRequest(
                                name="apply_patch",
                                arguments={"path": "gate.py", "old_text": "if n > 10:", "new_text": "if n >= 10:"},
                            ),
                            ToolCallRequest(
                                name="write_file",
                                arguments={
                                    "path": "test_gate.py",
                                    "content": "from gate import allow\n\ndef test_basic():\n    assert allow(5) is False\n    assert allow(10) is True\n    assert allow(15) is True\n",
                                },
                            ),
                        ]
                    )
                return LLMResponse(content="Co-evolved.")
            return LLMResponse(content="Done.")

        return MockLLMProvider(handler=handler)

    store = SQLiteRunStore(tmp_path / "runs.db")
    out_dir = tmp_path / "eval_out"
    runner = BenchmarkRunner(provider_factory=make_mock, store=store)
    result = runner.run_suite(
        tasks=[task],
        profiles=[AgentProfile.STANDARD_DTF, AgentProfile.MUTFORGE],
        base_config=RunConfig(model="mock-deepseek", mutation_score_threshold=0.95),
        out_dir=out_dir,
    )

    by_prof = {a.profile: a for a in result.aggregates}
    # Standard Dev-Test-Fix passes self tests (100%) yet FAILS hidden boundary test (0%)!
    assert by_prof["standard_dtf"].self_pass_rate == 1.0
    assert by_prof["standard_dtf"].hidden_pass_rate == 0.0
    # MutForge catches the survived boundary mutant and PASSES hidden acceptance tests (100%)!
    assert by_prof["mutforge"].hidden_pass_rate == 1.0
    assert (by_prof["mutforge"].avg_final_mutation_score or 0.0) > (
        by_prof["standard_dtf"].avg_final_mutation_score or 0.0
    )

    assert (out_dir / "eval_results.json").exists()
    assert (out_dir / "eval_report.md").exists()
    assert (out_dir / "charts" / "ablation_pass_and_mutation.png").exists()
    assert (out_dir / "charts" / "cost_vs_accuracy.png").exists()
