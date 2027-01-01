"""Phase-isolated system and user prompts for MutForge SDLC stages."""

from __future__ import annotations

from mutforge.protocol.models import PlanSpec, TaskMode, TaskSpec, TestRunResult

SYSTEM_BASE = (
    "You are MutForge, a disciplined software engineering agent working inside an isolated Python repository. "
    "Use the provided tools carefully, make minimal high-precision edits, and strictly follow the specification."
)

PLAN_SYSTEM = (
    SYSTEM_BASE
    + "\n\nCURRENT PHASE: PLAN (Read-Only). "
    "Inspect the workspace files using read-only tools, then output a concise JSON plan with keys: "
    "`summary`, `target_files`, `new_files`, `test_files`, `edge_cases`, `implementation_steps`. "
    "Do not attempt to edit files in this phase."
)

IMPLEMENT_SYSTEM = (
    SYSTEM_BASE
    + "\n\nCURRENT PHASE: IMPLEMENT. "
    "Implement the requested feature or bugfix in the source files using `write_file` or `apply_patch`. "
    "Focus ONLY on production source code (do not write tests yet unless required by the profile). "
    "When finished implementing, briefly summarize your changes without calling more tools."
)

TEST_GEN_SYSTEM = (
    SYSTEM_BASE
    + "\n\nCURRENT PHASE: TEST_GEN (Independent Spec-Driven Testing). "
    "Write thorough, concise pytest unit tests (~10-25 high-signal tests) based primarily on the ORIGINAL "
    "SPECIFICATION and public interfaces, covering normal paths, boundary conditions, empty/invalid inputs, "
    "and invariants. Keep tests deterministic (use injected clocks/fake timers rather than real wall-clock "
    "sleeps whenever possible). Do NOT tamper with protected pre-existing test files. Create or update "
    "dedicated test file(s) and finish."
)

DIAGNOSE_FIX_SYSTEM = (
    SYSTEM_BASE
    + "\n\nCURRENT PHASE: DIAGNOSE_FIX. "
    "Carefully trace BOTH the source code AND the failing test line-by-line against the Original Specification. "
    "If the implementation violates the specification, fix the implementation. "
    "If a newly generated (NON-PROTECTED) self-test contains a bug in its own setup, clock math, side-effect "
    "assumptions, or expected value that contradicts the Original Specification, fix that self-test directly. "
    "NEVER modify protected pre-existing test files or delete/weaken valid specification assertions. "
    "Strictly obey negative constraints from prior rolled-back attempts and NEVER repeat a rolled-back patch."
)

CO_EVOLVE_SYSTEM = (
    SYSTEM_BASE
    + "\n\nCURRENT PHASE: MUTATION-GUIDED CO-EVOLUTION. "
    "The Mutation Gate injected semantic faults into your modified lines and they SURVIVED your test suite. "
    "Compare each survived mutant against the ORIGINAL SPECIFICATION: either strengthen your tests to kill "
    "the mutant, or fix the latent bug in the source code if the mutant exposed one. "
    "Do not weaken existing tests."
)


def build_plan_prompt(task: TaskSpec) -> str:
    mode_hint = (
        "This is a BUGFIX task (TDD): plan both the reproduction test and the minimal root-cause fix."
        if task.mode == TaskMode.BUGFIX
        else "This is a FEATURE task: plan clean modular implementation and thorough boundary unit tests."
    )
    return (
        f"Task ID: {task.task_id}\n"
        f"Title: {task.title}\n"
        f"Mode: {task.mode.value} ({mode_hint})\n"
        f"Suggested target files: {task.target_files}\n\n"
        f"Specification:\n{task.description}\n\n"
        "First inspect the workspace with `list_files` / `read_file`, then return a JSON plan."
    )


def build_implement_prompt(task: TaskSpec, plan: PlanSpec) -> str:
    return (
        f"Specification ({task.title}):\n{task.description}\n\n"
        f"Approved Plan:\n{plan.model_dump_json(indent=2)}\n\n"
        "Implement the required changes cleanly in the source files."
    )


def build_test_gen_prompt(task: TaskSpec, plan: PlanSpec, existing_files: list[str]) -> str:
    bugfix_hint = (
        "Since this is a BUGFIX task, make sure to include explicit regression tests reproducing the reported issue."
        if task.mode == TaskMode.BUGFIX
        else "Include boundary, corner-case, error-handling, and invariant tests derived from the specification."
    )
    return (
        f"Original Specification ({task.title}):\n{task.description}\n\n"
        f"Planned edge cases to test: {plan.edge_cases}\n"
        f"Planned test files: {plan.test_files}\n"
        f"Workspace files: {existing_files}\n"
        f"Protected pre-existing tests (read-only): {task.protected_test_files}\n\n"
        f"{bugfix_hint}\n"
        "Read only the public interface/signatures you need, then write pytest tests using `write_file` or `apply_patch`."
    )


def build_diagnose_prompt(
    task: TaskSpec,
    test_result: TestRunResult,
    negative_memory: list[str],
    round_idx: int,
    protected_files: set[str] | None = None,
) -> str:
    mem_block = (
        "\nNegative Constraints (DO NOT repeat failed strategies):\n"
        + "\n".join(f"- {m}" for m in negative_memory)
        if negative_memory
        else ""
    )
    failed_list = ", ".join(test_result.failed_tests[:10]) or "(see pytest output below)"
    protected_list = sorted(protected_files) if protected_files else []
    return (
        f"Fix Round {round_idx} for task '{task.title}'.\n\n"
        f"Original Specification:\n{task.description}\n\n"
        f"Protected pre-existing tests (read-only): {protected_list}\n"
        f"Failing tests: {failed_list}\n\n"
        f"Pytest Failure Summary (passed={test_result.passed_count}, failed={test_result.failed_count}, "
        f"errors={test_result.error_count}, signature={test_result.failure_signature}):\n"
        f"```text\n{test_result.compressed_output}\n```\n"
        f"{mem_block}\n\n"
        "Inspect the failing code/test if needed, apply a targeted fix, and stop once patched."
    )


def build_co_evolve_prompt(
    task: TaskSpec,
    challenge_text: str,
    round_idx: int,
) -> str:
    return (
        f"Co-Evolution Round {round_idx} for task '{task.title}'.\n\n"
        f"Original Specification:\n{task.description}\n\n"
        f"{challenge_text}\n\n"
        "Use `read_file`, `apply_patch`, or `write_file` to resolve the survived mutants, then finish."
    )
