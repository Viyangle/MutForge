"""Data contracts shared across runtime, tools, mutation engine, storage, and UI."""

from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
from typing import Any
from uuid import uuid4

from pydantic import BaseModel, Field


def utc_now() -> datetime:
    return datetime.now(UTC)


class TaskMode(StrEnum):
    FEATURE = "feature"
    BUGFIX = "bugfix"


class AgentProfile(StrEnum):
    """Ablation profiles supported natively by the runtime."""

    DIRECT = "direct"
    DEV_ONLY = "dev_only"
    STANDARD_DTF = "standard_dtf"
    MUTFORGE = "mutforge"


class Phase(StrEnum):
    INIT = "init"
    PLAN = "plan"
    IMPLEMENT = "implement"
    TEST_GEN = "test_gen"
    VERIFY = "verify"
    DIAGNOSE_FIX = "diagnose_fix"
    MUTATION_GATE = "mutation_gate"
    CO_EVOLVE = "co_evolve"
    REVIEW_GATE = "review_gate"
    COMPLETED = "completed"
    FAILED = "failed"


class EventType(StrEnum):
    RUN_STARTED = "run_started"
    PHASE_CHANGED = "phase_changed"
    LLM_CALL = "llm_call"
    TOOL_CALL = "tool_call"
    CHECKPOINT_SAVED = "checkpoint_saved"
    CHECKPOINT_ROLLBACK = "checkpoint_rollback"
    TEST_RESULT = "test_result"
    MUTATION_RESULT = "mutation_result"
    NEGATIVE_MEMORY_ADDED = "negative_memory_added"
    RUN_FINISHED = "run_finished"
    ERROR = "error"


class TaskSpec(BaseModel):
    task_id: str = Field(default_factory=lambda: f"task-{uuid4().hex[:8]}")
    title: str
    description: str
    mode: TaskMode = TaskMode.FEATURE
    workspace_dir: str
    target_files: list[str] = Field(default_factory=list)
    protected_test_files: list[str] = Field(default_factory=list)
    test_command: list[str] = Field(default_factory=lambda: ["-m", "pytest", "-q", "-v", "--tb=short"])
    metadata: dict[str, Any] = Field(default_factory=dict)


class PlanSpec(BaseModel):
    summary: str = ""
    target_files: list[str] = Field(default_factory=list)
    new_files: list[str] = Field(default_factory=list)
    test_files: list[str] = Field(default_factory=list)
    edge_cases: list[str] = Field(default_factory=list)
    implementation_steps: list[str] = Field(default_factory=list)


class LLMUsage(BaseModel):
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    cache_hit_tokens: int = 0
    estimated_cost_usd: float = 0.0


class ToolCallRequest(BaseModel):
    id: str = Field(default_factory=lambda: f"call_{uuid4().hex[:10]}")
    name: str
    arguments: dict[str, Any] = Field(default_factory=dict)


class ToolResult(BaseModel):
    call_id: str
    name: str
    ok: bool
    output: str = ""
    error: str | None = None
    truncated: bool = False
    duration_ms: float = 0.0
    metadata: dict[str, Any] = Field(default_factory=dict)


class LLMResponse(BaseModel):
    content: str = ""
    tool_calls: list[ToolCallRequest] = Field(default_factory=list)
    reasoning_content: str | None = None
    model: str = "mock"
    usage: LLMUsage = Field(default_factory=LLMUsage)
    latency_ms: float = 0.0
    raw_finish_reason: str | None = None


class TestRunResult(BaseModel):
    passed: bool
    exit_code: int
    passed_count: int = 0
    failed_count: int = 0
    error_count: int = 0
    total_count: int = 0
    passed_tests: list[str] = Field(default_factory=list)
    failed_tests: list[str] = Field(default_factory=list)
    failure_signature: str = ""
    compressed_output: str = ""
    raw_output: str = ""
    duration_ms: float = 0.0


class MutantStatus(StrEnum):
    KILLED = "killed"
    SURVIVED = "survived"
    TIMEOUT = "timeout"
    ERROR = "error"


class MutantRecord(BaseModel):
    mutant_id: str
    file_path: str
    function_name: str
    line_number: int
    operator: str
    original_code: str
    mutated_code: str
    status: MutantStatus = MutantStatus.SURVIVED
    killing_test: str | None = None
    duration_ms: float = 0.0


class MutationReport(BaseModel):
    total_mutants: int = 0
    killed: int = 0
    survived: int = 0
    timeouts: int = 0
    errors: int = 0
    mutation_score: float = 1.0
    duration_ms: float = 0.0
    changed_files: list[str] = Field(default_factory=list)
    mutants: list[MutantRecord] = Field(default_factory=list)

    @property
    def survived_mutants(self) -> list[MutantRecord]:
        return [m for m in self.mutants if m.status == MutantStatus.SURVIVED]


class RunEvent(BaseModel):
    event_id: str = Field(default_factory=lambda: uuid4().hex[:12])
    run_id: str
    seq: int
    timestamp: datetime = Field(default_factory=utc_now)
    phase: Phase
    event_type: EventType
    payload: dict[str, Any] = Field(default_factory=dict)


class RunConfig(BaseModel):
    profile: AgentProfile = AgentProfile.MUTFORGE
    model: str = "deepseek-chat"
    temperature: float = 0.0
    max_tool_steps_per_phase: int = 8
    max_fix_rounds: int = 4
    max_co_evolve_rounds: int = 2
    mutation_score_threshold: float = 0.85
    max_mutants_per_round: int = 16
    max_challenges_per_round: int = 3
    mutant_timeout_seconds: float = 10.0
    test_timeout_seconds: float = 30.0
    enable_rollback: bool = True
    protect_existing_tests: bool = True


class RunSummary(BaseModel):
    run_id: str
    task_id: str
    profile: AgentProfile
    model: str
    status: str  # "completed" | "failed"
    final_phase: Phase
    tests_passed: bool = False
    initial_mutation_score: float | None = None
    final_mutation_score: float | None = None
    fix_rounds: int = 0
    co_evolve_rounds: int = 0
    rollbacks: int = 0
    total_llm_calls: int = 0
    total_tool_calls: int = 0
    total_tokens: int = 0
    cache_hit_tokens: int = 0
    estimated_cost_usd: float = 0.0
    duration_ms: float = 0.0
    changed_files: list[str] = Field(default_factory=list)
    review_notes: list[str] = Field(default_factory=list)
    error: str | None = None
