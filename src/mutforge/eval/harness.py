"""Dual-track benchmark loader, ablation runner, and Markdown report generator."""

from __future__ import annotations

import json
import shutil
import tempfile
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

from pydantic import BaseModel, Field

from mutforge.llm.provider import LLMProvider
from mutforge.mutation.engine import DiffScopedMutationEngine
from mutforge.protocol.models import AgentProfile, RunConfig, TaskMode, TaskSpec
from mutforge.runtime.engine import MutForgeEngine
from mutforge.sandbox.runner import LocalSubprocessSandbox, SandboxBackend
from mutforge.sandbox.workspace import WorkspaceManager
from mutforge.storage.store import SQLiteRunStore


class BenchmarkTask(BaseModel):
    task_id: str
    track: str
    mode: TaskMode
    title: str
    description: str
    target_files: list[str] = Field(default_factory=list)
    protected_test_files: list[str] = Field(default_factory=list)
    workspace_dir: str
    hidden_tests_dir: str


class TaskEvalRecord(BaseModel):
    task_id: str
    track: str
    title: str
    profile: str
    model: str
    run_id: str
    self_tests_passed: bool
    hidden_passed: bool
    hidden_passed_count: int = 0
    hidden_total_count: int = 0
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
    error: str | None = None


class ProfileAggregate(BaseModel):
    profile: str
    total_tasks: int
    self_pass_rate: float
    hidden_pass_rate: float
    avg_initial_mutation_score: float | None = None
    avg_final_mutation_score: float | None = None
    avg_tokens: float
    avg_cost_usd: float
    avg_duration_ms: float
    avg_co_evolve_rounds: float
    total_rollbacks: int


class EvalSuiteResult(BaseModel):
    generated_at: str = Field(default_factory=lambda: datetime.now(UTC).isoformat())
    model: str
    profiles: list[str]
    aggregates: list[ProfileAggregate]
    records: list[TaskEvalRecord]


def load_benchmark_tasks(
    benchmarks_dir: str | Path,
    track: str | None = None,
    task_ids: list[str] | None = None,
) -> list[BenchmarkTask]:
    """Discover and load benchmark task manifests under benchmarks_dir."""
    root = Path(benchmarks_dir).resolve()
    tasks: list[BenchmarkTask] = []
    for manifest in sorted(root.rglob("task.json")):
        data = json.loads(manifest.read_text(encoding="utf-8"))
        task_dir = manifest.parent
        task = BenchmarkTask(
            task_id=data["task_id"],
            track=data.get("track", "unknown"),
            mode=TaskMode(data.get("mode", "feature")),
            title=data["title"],
            description=data["description"],
            target_files=list(data.get("target_files") or []),
            protected_test_files=list(data.get("protected_test_files") or []),
            workspace_dir=str((task_dir / "workspace").resolve()),
            hidden_tests_dir=str((task_dir / "hidden_tests").resolve()),
        )
        if track and task.track != track:
            continue
        if task_ids and task.task_id not in task_ids:
            continue
        tasks.append(task)
    return tasks


def aggregate_records(profiles: list[str], records: list[TaskEvalRecord]) -> list[ProfileAggregate]:
    aggregates: list[ProfileAggregate] = []
    for profile in profiles:
        group = [r for r in records if r.profile == profile]
        if not group:
            continue
        n = len(group)
        init_scores = [r.initial_mutation_score for r in group if r.initial_mutation_score is not None]
        final_scores = [r.final_mutation_score for r in group if r.final_mutation_score is not None]
        aggregates.append(
            ProfileAggregate(
                profile=profile,
                total_tasks=n,
                self_pass_rate=round(sum(1 for r in group if r.self_tests_passed) / n, 4),
                hidden_pass_rate=round(sum(1 for r in group if r.hidden_passed) / n, 4),
                avg_initial_mutation_score=(
                    round(sum(init_scores) / len(init_scores), 4) if init_scores else None
                ),
                avg_final_mutation_score=(
                    round(sum(final_scores) / len(final_scores), 4) if final_scores else None
                ),
                avg_tokens=round(sum(r.total_tokens for r in group) / n, 1),
                avg_cost_usd=round(sum(r.estimated_cost_usd for r in group) / n, 6),
                avg_duration_ms=round(sum(r.duration_ms for r in group) / n, 1),
                avg_co_evolve_rounds=round(sum(r.co_evolve_rounds for r in group) / n, 2),
                total_rollbacks=sum(r.rollbacks for r in group),
            )
        )
    return aggregates


def render_markdown_report(result: EvalSuiteResult) -> str:
    """Render a course- and paper-ready Markdown ablation report."""
    lines = [
        "# MutForge Ablation Evaluation Report",
        "",
        f"- **Generated At (UTC):** `{result.generated_at}`",
        f"- **Model:** `{result.model}`",
        f"- **Profiles Evaluated:** `{', '.join(result.profiles)}`",
        "",
        "## 1. Aggregate Comparison (RQ1 / RQ2 / RQ3)",
        "",
        "| Profile | Tasks | Self-Test Pass | Hidden Pass@1 (RQ1) | Mutation Score Init -> Final (RQ2) | Avg Tokens | Avg Cost (USD) | Avg Latency (s) | Co-Evolve Rounds | Rollbacks |",
        "| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]
    for agg in result.aggregates:
        if agg.avg_initial_mutation_score is not None and agg.avg_final_mutation_score is not None:
            ms_str = f"{agg.avg_initial_mutation_score:.1%} -> {agg.avg_final_mutation_score:.1%}"
        elif agg.avg_final_mutation_score is not None:
            ms_str = f"{agg.avg_final_mutation_score:.1%}"
        else:
            ms_str = "N/A"
        lines.append(
            f"| `{agg.profile}` | {agg.total_tasks} | {agg.self_pass_rate:.1%} | "
            f"**{agg.hidden_pass_rate:.1%}** | {ms_str} | {agg.avg_tokens:.0f} | "
            f"${agg.avg_cost_usd:.5f} | {agg.avg_duration_ms / 1000.0:.1f}s | "
            f"{agg.avg_co_evolve_rounds:.2f} | {agg.total_rollbacks} |"
        )

    lines.extend(
        [
            "",
            "## 2. Per-Task Hidden Acceptance Matrix",
            "",
            "| Task ID | Track | " + " | ".join(f"`{p}`" for p in result.profiles) + " |",
            "| :--- | :---: | " + " | ".join(":---:" for _ in result.profiles) + " |",
        ]
    )
    by_task: dict[str, dict[str, TaskEvalRecord]] = {}
    task_tracks: dict[str, str] = {}
    for rec in result.records:
        by_task.setdefault(rec.task_id, {})[rec.profile] = rec
        task_tracks[rec.task_id] = rec.track

    for tid in sorted(by_task):
        cells: list[str] = []
        for p in result.profiles:
            rec = by_task[tid].get(p)
            if rec is None:
                cells.append("-")
            else:
                badge = "PASS" if rec.hidden_passed else "FAIL"
                ms = f" ({rec.final_mutation_score:.0%})" if rec.final_mutation_score is not None else ""
                cells.append(f"{badge}{ms}")
        lines.append(f"| `{tid}` | {task_tracks[tid]} | " + " | ".join(cells) + " |")

    lines.append("")
    return "\n".join(lines)


class BenchmarkRunner:
    """Runs ablation profiles over isolated temporary workspaces and evaluates hidden tests."""

    def __init__(
        self,
        provider_factory: Callable[[], LLMProvider],
        store: SQLiteRunStore | None = None,
        sandbox: SandboxBackend | None = None,
    ) -> None:
        self.provider_factory = provider_factory
        self.store = store
        self.sandbox = sandbox or LocalSubprocessSandbox()

    def run_suite(
        self,
        tasks: list[BenchmarkTask],
        profiles: list[AgentProfile],
        base_config: RunConfig | None = None,
        out_dir: str | Path | None = None,
        progress_cb: Callable[[str], None] | None = None,
    ) -> EvalSuiteResult:
        records: list[TaskEvalRecord] = []
        model_name = base_config.model if base_config else "unknown"

        profile_names = [p.value for p in profiles]
        out_path = Path(out_dir) if out_dir is not None else None
        if out_path is not None:
            out_path.mkdir(parents=True, exist_ok=True)

        for idx, task in enumerate(tasks, start=1):
            for profile in profiles:
                if progress_cb:
                    progress_cb(
                        f"[{idx}/{len(tasks)}] Running {task.task_id} ({profile.value})..."
                    )
                rec = self._run_single(task, profile, base_config)
                model_name = rec.model
                records.append(rec)
                if progress_cb:
                    ms_txt = (
                        f"{rec.initial_mutation_score:.0%}->{rec.final_mutation_score:.0%}"
                        if rec.initial_mutation_score is not None
                        and rec.final_mutation_score is not None
                        else "-"
                    )
                    progress_cb(
                        f"  -> done {task.task_id} ({profile.value}): "
                        f"self={'PASS' if rec.self_tests_passed else 'FAIL'} "
                        f"hidden={'PASS' if rec.hidden_passed else 'FAIL'} "
                        f"({rec.hidden_passed_count}/{rec.hidden_total_count}) "
                        f"ms={ms_txt} fix={rec.fix_rounds} coe={rec.co_evolve_rounds} "
                        f"rb={rec.rollbacks} {rec.duration_ms / 1000.0:.1f}s"
                    )

            # Persist incremental progress after each task so long runs are resumable/inspectable
            if out_path is not None:
                partial = EvalSuiteResult(
                    model=model_name,
                    profiles=profile_names,
                    aggregates=aggregate_records(profile_names, records),
                    records=records,
                )
                (out_path / "eval_results.json").write_text(
                    partial.model_dump_json(indent=2), encoding="utf-8"
                )
                (out_path / "eval_report.md").write_text(
                    render_markdown_report(partial), encoding="utf-8"
                )

        result = EvalSuiteResult(
            model=model_name,
            profiles=profile_names,
            aggregates=aggregate_records(profile_names, records),
            records=records,
        )

        if out_path is not None:
            (out_path / "eval_results.json").write_text(
                result.model_dump_json(indent=2), encoding="utf-8"
            )
            (out_path / "eval_report.md").write_text(
                render_markdown_report(result), encoding="utf-8"
            )
            from mutforge.eval.charts import generate_eval_charts

            generate_eval_charts(result, out_path)

        return result

    def _run_single(
        self,
        task: BenchmarkTask,
        profile: AgentProfile,
        base_config: RunConfig | None,
    ) -> TaskEvalRecord:
        provider = self.provider_factory()
        cfg = (base_config.model_copy(deep=True) if base_config else RunConfig()).model_copy(
            update={"profile": profile, "model": provider.model_name}
        )

        with tempfile.TemporaryDirectory(prefix=f"mutforge_{task.task_id}_") as tmp_dir:
            work_dir = Path(tmp_dir) / "workspace"
            shutil.copytree(task.workspace_dir, work_dir)

            # Capture baseline before running engine so post-hoc mutation evaluation can scope diffs.
            pre_ws = WorkspaceManager(work_dir)

            engine = MutForgeEngine(provider=provider, store=self.store, sandbox=self.sandbox)
            spec = TaskSpec(
                task_id=task.task_id,
                title=task.title,
                description=task.description,
                mode=task.mode,
                workspace_dir=str(work_dir),
                target_files=list(task.target_files),
                protected_test_files=list(task.protected_test_files),
            )
            summary = engine.run(spec, cfg)

            init_ms = summary.initial_mutation_score
            final_ms = summary.final_mutation_score

            # Post-hoc apples-to-apples mutation score measurement for STANDARD_DTF when self-tests pass
            if profile == AgentProfile.STANDARD_DTF and summary.tests_passed and final_ms is None:
                mut_engine = DiffScopedMutationEngine(
                    workspace=pre_ws,
                    sandbox=self.sandbox,
                    max_mutants=cfg.max_mutants_per_round,
                    mutant_timeout_seconds=cfg.mutant_timeout_seconds,
                )
                post_report = mut_engine.evaluate(
                    since_checkpoint=pre_ws.baseline_id,
                    fallback_target_files=task.target_files,
                )
                init_ms = post_report.mutation_score
                final_ms = post_report.mutation_score

            # Copy hidden acceptance tests strictly AFTER agent finishes and evaluate true Pass@1.
            hidden_dst = work_dir / "__mutforge_hidden_tests__"
            shutil.copytree(task.hidden_tests_dir, hidden_dst)
            hidden_res = self.sandbox.run_pytest(
                work_dir,
                args=["-m", "pytest", "-v", "--tb=short", "__mutforge_hidden_tests__"],
                timeout_seconds=cfg.test_timeout_seconds,
            )

        return TaskEvalRecord(
            task_id=task.task_id,
            track=task.track,
            title=task.title,
            profile=profile.value,
            model=summary.model,
            run_id=summary.run_id,
            self_tests_passed=summary.tests_passed,
            hidden_passed=hidden_res.passed,
            hidden_passed_count=hidden_res.passed_count,
            hidden_total_count=hidden_res.total_count,
            initial_mutation_score=init_ms,
            final_mutation_score=final_ms,
            fix_rounds=summary.fix_rounds,
            co_evolve_rounds=summary.co_evolve_rounds,
            rollbacks=summary.rollbacks,
            total_llm_calls=summary.total_llm_calls,
            total_tool_calls=summary.total_tool_calls,
            total_tokens=summary.total_tokens,
            cache_hit_tokens=summary.cache_hit_tokens,
            estimated_cost_usd=summary.estimated_cost_usd,
            duration_ms=summary.duration_ms,
            error=summary.error,
        )
