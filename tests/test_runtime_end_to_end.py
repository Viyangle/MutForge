"""End-to-end offline FSM tests demonstrating Mutation-Guided Co-Evolution and Rollback."""

from pathlib import Path
from typing import Any

from mutforge.llm.provider import MockLLMProvider
from mutforge.protocol.models import (
    AgentProfile,
    EventType,
    LLMResponse,
    Phase,
    RunConfig,
    TaskMode,
    TaskSpec,
    ToolCallRequest,
)
from mutforge.runtime.engine import MutForgeEngine
from mutforge.storage.store import SQLiteRunStore


def test_mutforge_co_evolution_catches_and_fixes_hidden_boundary_bug(tmp_path: Path) -> None:
    """Demonstrates MutForge's core thesis offline:
    1. Agent initially implements an off-by-one bug (`amount > 100` instead of `>= 100`).
    2. Agent writes weak happy-path tests (50, 150) -> pytest passes 100% green!
    3. Diff-Scoped Mutation Gate injects `>` -> `>=` and detects a SURVIVED mutant.
    4. Co-Evolution challenges the agent -> agent fixes source (`>= 100`) AND adds boundary test (`100`).
    5. Final mutation score reaches 100% and hidden boundary test passes.
    """
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "discount.py").write_text(
        "def is_eligible(amount: int) -> bool:\n    raise NotImplementedError\n",
        encoding="utf-8",
    )
    db_path = tmp_path / "trace.db"
    store = SQLiteRunStore(db_path)

    state = {"impl_done": False, "test_done": False, "coevolve_done": False}

    def scripted_handler(messages: list[dict[str, Any]], _tools: Any) -> LLMResponse:
        sys_msg = messages[0]["content"]
        if "CURRENT PHASE: PLAN" in sys_msg:
            return LLMResponse(
                content=(
                    '{"summary": "Implement is_eligible for amount >= 100", '
                    '"target_files": ["discount.py"], "test_files": ["test_discount.py"], '
                    '"edge_cases": ["amount == 100"]}'
                )
            )
        if "CURRENT PHASE: IMPLEMENT" in sys_msg:
            if not state["impl_done"]:
                state["impl_done"] = True
                # Intentional subtle off-by-one bug: `>` instead of `>=`
                return LLMResponse(
                    tool_calls=[
                        ToolCallRequest(
                            name="write_file",
                            arguments={
                                "path": "discount.py",
                                "content": (
                                    "def is_eligible(amount: int) -> bool:\n"
                                    "    if amount > 100:\n"
                                    "        return True\n"
                                    "    return False\n"
                                ),
                            },
                        )
                    ]
                )
            return LLMResponse(content="Implementation written.")

        if "CURRENT PHASE: TEST_GEN" in sys_msg:
            if not state["test_done"]:
                state["test_done"] = True
                # Weak tests that pass despite the off-by-one bug!
                return LLMResponse(
                    tool_calls=[
                        ToolCallRequest(
                            name="write_file",
                            arguments={
                                "path": "test_discount.py",
                                "content": (
                                    "from discount import is_eligible\n\n"
                                    "def test_happy_paths():\n"
                                    "    assert is_eligible(50) is False\n"
                                    "    assert is_eligible(150) is True\n"
                                ),
                            },
                        )
                    ]
                )
            return LLMResponse(content="Tests written.")

        if "CURRENT PHASE: MUTATION-GUIDED CO-EVOLUTION" in sys_msg:
            if not state["coevolve_done"]:
                state["coevolve_done"] = True
                return LLMResponse(
                    tool_calls=[
                        ToolCallRequest(
                            name="apply_patch",
                            arguments={
                                "path": "discount.py",
                                "old_text": "if amount > 100:",
                                "new_text": "if amount >= 100:",
                            },
                        ),
                        ToolCallRequest(
                            name="write_file",
                            arguments={
                                "path": "test_discount.py",
                                "content": (
                                    "from discount import is_eligible\n\n"
                                    "def test_happy_paths():\n"
                                    "    assert is_eligible(50) is False\n"
                                    "    assert is_eligible(100) is True\n"
                                    "    assert is_eligible(150) is True\n"
                                ),
                            },
                        ),
                    ]
                )
            return LLMResponse(content="Fixed boundary bug and strengthened test.")

        return LLMResponse(content="Done.")

    engine = MutForgeEngine(provider=MockLLMProvider(handler=scripted_handler), store=store)
    task = TaskSpec(
        task_id="demo-boundary",
        title="Discount eligibility boundary",
        description="Return True iff amount >= 100, else False.",
        mode=TaskMode.FEATURE,
        workspace_dir=str(repo),
        target_files=["discount.py"],
    )
    config = RunConfig(
        profile=AgentProfile.MUTFORGE,
        model="mock-deepseek",
        mutation_score_threshold=0.95,
        max_co_evolve_rounds=2,
    )

    summary = engine.run(task, config)

    assert summary.status == "completed"
    assert summary.tests_passed is True
    assert summary.co_evolve_rounds == 1
    assert summary.initial_mutation_score is not None
    assert summary.final_mutation_score is not None
    assert summary.final_mutation_score > summary.initial_mutation_score
    assert "amount >= 100" in (repo / "discount.py").read_text(encoding="utf-8")

    # Verify SQLite trace contains full lifecycle events
    events = store.get_events(summary.run_id)
    phases = [e.phase for e in events if e.event_type == EventType.PHASE_CHANGED]
    assert Phase.PLAN in phases
    assert Phase.MUTATION_GATE in phases
    assert Phase.CO_EVOLVE in phases
    assert Phase.COMPLETED in phases


def test_runtime_rolls_back_on_regression_during_fix(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "math_ops.py").write_text(
        "def inc(x: int) -> int:\n    return x + 1\n\ndef dec(x: int) -> int:\n    return x + 99\n",
        encoding="utf-8",
    )
    (repo / "test_math_ops.py").write_text(
        "from math_ops import inc, dec\n\n"
        "def test_inc():\n    assert inc(1) == 2\n\n"
        "def test_dec():\n    assert dec(2) == 1\n",
        encoding="utf-8",
    )

    store = SQLiteRunStore(tmp_path / "trace.db")
    fix_attempt = {"n": 0}

    def handler(messages: list[dict[str, Any]], _tools: Any) -> LLMResponse:
        sys_msg = messages[0]["content"]
        if "CURRENT PHASE: PLAN" in sys_msg:
            return LLMResponse(content='{"summary": "Fix dec", "target_files": ["math_ops.py"]}')
        if "CURRENT PHASE: IMPLEMENT" in sys_msg:
            return LLMResponse(content="Skipping initial edit to trigger fix loop.")
        if "CURRENT PHASE: TEST_GEN" in sys_msg:
            return LLMResponse(content="Existing tests already present.")
        if "CURRENT PHASE: DIAGNOSE_FIX" in sys_msg:
            if messages[-1]["role"] == "tool":
                return LLMResponse(content="Patched.")
            fix_attempt["n"] += 1
            if fix_attempt["n"] == 1:
                # Bad fix: breaks `inc` too -> passed drops 1 -> 0 -> triggers rollback!
                return LLMResponse(
                    tool_calls=[
                        ToolCallRequest(
                            name="write_file",
                            arguments={
                                "path": "math_ops.py",
                                "content": "def inc(x: int) -> int:\n    return 0\n\ndef dec(x: int) -> int:\n    return 0\n",
                            },
                        )
                    ]
                )
            if fix_attempt["n"] == 2:
                # Verify negative constraint was injected after rollback!
                assert "Negative Constraints" in messages[1]["content"]
                return LLMResponse(
                    tool_calls=[
                        ToolCallRequest(
                            name="apply_patch",
                            arguments={
                                "path": "math_ops.py",
                                "old_text": "return x + 99",
                                "new_text": "return x - 1",
                            },
                        )
                    ]
                )
            return LLMResponse(content="Patched.")
        return LLMResponse(content="Done.")

    engine = MutForgeEngine(provider=MockLLMProvider(handler=handler), store=store)
    task = TaskSpec(
        task_id="demo-rollback",
        title="Fix dec without breaking inc",
        description="Fix dec(x) to return x - 1.",
        mode=TaskMode.BUGFIX,
        workspace_dir=str(repo),
        target_files=["math_ops.py"],
    )
    summary = engine.run(
        task,
        RunConfig(profile=AgentProfile.STANDARD_DTF, model="mock-deepseek", max_fix_rounds=3),
    )

    assert summary.status == "completed"
    assert summary.tests_passed is True
    assert summary.rollbacks == 1
    assert summary.fix_rounds == 2
