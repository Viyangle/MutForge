"""Deterministic SDLC FSM engine with event sourcing, rollback, and mutation co-evolution."""

from __future__ import annotations

import json
import re
import time
from typing import Any
from uuid import uuid4

from mutforge.llm.provider import LLMProvider
from mutforge.mutation.engine import DiffScopedMutationEngine, format_adversarial_challenge
from mutforge.protocol.models import (
    AgentProfile,
    EventType,
    MutationReport,
    Phase,
    PlanSpec,
    RunConfig,
    RunSummary,
    TaskSpec,
    TestRunResult,
)
from mutforge.runtime.prompts import (
    CO_EVOLVE_SYSTEM,
    DIAGNOSE_FIX_SYSTEM,
    IMPLEMENT_SYSTEM,
    PLAN_SYSTEM,
    TEST_GEN_SYSTEM,
    build_co_evolve_prompt,
    build_diagnose_prompt,
    build_implement_prompt,
    build_plan_prompt,
    build_test_gen_prompt,
)
from mutforge.sandbox.runner import LocalSubprocessSandbox, SandboxBackend
from mutforge.sandbox.workspace import WorkspaceManager
from mutforge.storage.store import SQLiteRunStore
from mutforge.tools.registry import ToolPermission, ToolPolicy, ToolRegistry, is_test_path


def _extract_plan_spec(text: str, task: TaskSpec) -> PlanSpec:
    """Parse JSON plan robustly from LLM output, falling back to task metadata."""
    fenced = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.DOTALL)
    raw = fenced.group(1) if fenced else text
    start = raw.find("{")
    end = raw.rfind("}")
    if start != -1 and end > start:
        try:
            data = json.loads(raw[start : end + 1])
            if isinstance(data, dict):
                return PlanSpec(
                    summary=str(data.get("summary") or task.title),
                    target_files=[str(x) for x in data.get("target_files") or task.target_files],
                    new_files=[str(x) for x in data.get("new_files") or []],
                    test_files=[str(x) for x in data.get("test_files") or []],
                    edge_cases=[str(x) for x in data.get("edge_cases") or []],
                    implementation_steps=[str(x) for x in data.get("implementation_steps") or []],
                )
        except json.JSONDecodeError:
            pass
    return PlanSpec(summary=text.strip()[:300] or task.title, target_files=list(task.target_files))


class MutForgeEngine:
    """Executes an end-to-end SDLC workflow across all ablation profiles."""

    def __init__(
        self,
        provider: LLMProvider,
        store: SQLiteRunStore | None = None,
        sandbox: SandboxBackend | None = None,
    ) -> None:
        self.provider = provider
        self.store = store
        self.sandbox = sandbox or LocalSubprocessSandbox()

    def run(self, task: TaskSpec, config: RunConfig | None = None) -> RunSummary:
        cfg = config or RunConfig(model=self.provider.model_name)
        run_id = f"run_{uuid4().hex[:10]}"
        t0 = time.perf_counter()

        workspace = WorkspaceManager(task.workspace_dir)
        tools = ToolRegistry(
            workspace=workspace,
            sandbox=self.sandbox,
            test_timeout_seconds=cfg.test_timeout_seconds,
        )
        protected_files = self._resolve_protected_tests(workspace, task, cfg)

        seq = 0
        current_phase = Phase.INIT
        metrics: dict[str, Any] = {
            "llm_calls": 0,
            "tool_calls": 0,
            "total_tokens": 0,
            "cache_hit_tokens": 0,
            "cost_usd": 0.0,
            "fix_rounds": 0,
            "co_evolve_rounds": 0,
            "rollbacks": 0,
        }

        def emit(event_type: EventType, payload: dict[str, Any] | None = None) -> None:
            nonlocal seq
            seq += 1
            if self.store is not None:
                self.store.append_event(
                    run_id=run_id,
                    seq=seq,
                    phase=current_phase,
                    event_type=event_type,
                    payload=payload or {},
                )

        def transition(next_phase: Phase, reason: str = "") -> None:
            nonlocal current_phase
            prev = current_phase
            current_phase = next_phase
            emit(
                EventType.PHASE_CHANGED,
                {"from": prev.value, "to": next_phase.value, "reason": reason},
            )

        if self.store is not None:
            self.store.create_run(
                run_id=run_id,
                task_id=task.task_id,
                title=task.title,
                profile=cfg.profile.value,
                model=cfg.model,
                workspace_dir=str(workspace.root),
            )
        emit(
            EventType.RUN_STARTED,
            {
                "task_id": task.task_id,
                "title": task.title,
                "profile": cfg.profile.value,
                "mode": task.mode.value,
                "protected_test_files": sorted(protected_files),
            },
        )

        initial_mutation_score: float | None = None
        final_mutation_score: float | None = None
        tests_passed = False
        review_notes: list[str] = []
        negative_memory: list[str] = []

        def run_agent_loop(
            system_prompt: str,
            user_prompt: str,
            policy: ToolPolicy,
            max_steps: int,
        ) -> str:
            messages: list[dict[str, Any]] = [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ]
            schemas = tools.get_openai_schemas(policy)
            last_content = ""

            for step in range(1, max_steps + 1):
                resp = self.provider.complete(
                    messages=messages,
                    tools=schemas if schemas else None,
                    temperature=cfg.temperature,
                )
                metrics["llm_calls"] += 1
                metrics["total_tokens"] += resp.usage.total_tokens
                metrics["cache_hit_tokens"] += resp.usage.cache_hit_tokens
                metrics["cost_usd"] = round(metrics["cost_usd"] + resp.usage.estimated_cost_usd, 6)

                emit(
                    EventType.LLM_CALL,
                    {
                        "step": step,
                        "model": resp.model,
                        "latency_ms": resp.latency_ms,
                        "usage": resp.usage.model_dump(),
                        "tool_calls": [tc.name for tc in resp.tool_calls],
                        "content_preview": resp.content[:400],
                    },
                )
                last_content = resp.content

                if not resp.tool_calls:
                    break

                # Append assistant message with tool_calls in OpenAI wire format
                messages.append(
                    {
                        "role": "assistant",
                        "content": resp.content or "",
                        "tool_calls": [
                            {
                                "id": tc.id,
                                "type": "function",
                                "function": {
                                    "name": tc.name,
                                    "arguments": json.dumps(tc.arguments, ensure_ascii=False),
                                },
                            }
                            for tc in resp.tool_calls
                        ],
                    }
                )

                for tc in resp.tool_calls:
                    result = tools.execute(tc, policy)
                    metrics["tool_calls"] += 1
                    emit(
                        EventType.TOOL_CALL,
                        {
                            "step": step,
                            "tool": tc.name,
                            "arguments": tc.arguments,
                            "ok": result.ok,
                            "duration_ms": result.duration_ms,
                            "error": result.error,
                            "output_preview": result.output[:350],
                        },
                    )
                    tool_payload = result.output if result.ok else f"ERROR: {result.error}"
                    messages.append(
                        {
                            "role": "tool",
                            "tool_call_id": tc.id,
                            "content": tool_payload,
                        }
                    )
            return last_content

        def run_verify() -> TestRunResult:
            res = self.sandbox.run_pytest(
                workspace.root,
                args=task.test_command,
                timeout_seconds=cfg.test_timeout_seconds,
            )
            emit(
                EventType.TEST_RESULT,
                {
                    "passed": res.passed,
                    "exit_code": res.exit_code,
                    "passed_count": res.passed_count,
                    "failed_count": res.failed_count,
                    "error_count": res.error_count,
                    "failure_signature": res.failure_signature,
                    "duration_ms": res.duration_ms,
                    "failed_tests": res.failed_tests[:10],
                },
            )
            return res

        def run_verify_and_fix_loop() -> bool:
            nonlocal tests_passed
            transition(Phase.VERIFY, "Run pytest verification")
            test_res = run_verify()
            if test_res.passed:
                tests_passed = True
                return True

            best_cp = workspace.save_checkpoint("before_fix")
            emit(
                EventType.CHECKPOINT_SAVED,
                {"checkpoint_id": best_cp, "passed_count": test_res.passed_count},
            )
            best_passed_count = test_res.passed_count
            seen_signatures: dict[str, int] = {}
            if test_res.failure_signature:
                seen_signatures[test_res.failure_signature] = 1

            fix_policy = ToolPolicy(
                allowed_permissions={ToolPermission.READ, ToolPermission.WRITE},
                protected_files=protected_files,
            )

            for r in range(1, cfg.max_fix_rounds + 1):
                metrics["fix_rounds"] += 1
                transition(Phase.DIAGNOSE_FIX, f"Fix round {r}/{cfg.max_fix_rounds}")
                fix_summary = run_agent_loop(
                    system_prompt=DIAGNOSE_FIX_SYSTEM,
                    user_prompt=build_diagnose_prompt(
                        task, test_res, negative_memory, r, protected_files=protected_files
                    ),
                    policy=fix_policy,
                    max_steps=cfg.max_tool_steps_per_phase,
                )
                round_changed_files = workspace.get_changed_files(since_checkpoint=best_cp)

                transition(Phase.VERIFY, f"Verify after fix round {r}")
                next_res = run_verify()
                if next_res.passed:
                    tests_passed = True
                    return True

                sig = next_res.failure_signature
                sig_count = seen_signatures.get(sig, 0) + 1 if sig else 0
                if sig:
                    seen_signatures[sig] = sig_count

                regressed = next_res.passed_count < best_passed_count
                oscillating = sig_count >= 2

                if cfg.enable_rollback and (regressed or oscillating):
                    reason = (
                        f"regression (passed dropped {best_passed_count} -> {next_res.passed_count})"
                        if regressed
                        else f"oscillation (repeated signature {sig})"
                    )
                    workspace.rollback(best_cp)
                    metrics["rollbacks"] += 1
                    emit(
                        EventType.CHECKPOINT_ROLLBACK,
                        {"checkpoint_id": best_cp, "reason": reason},
                    )
                    edited_desc = ", ".join(round_changed_files) or "no files changed"
                    rationale = " ".join(fix_summary.strip().split())[:160]
                    rationale_part = f" ({rationale})" if rationale else ""
                    failing_test_files = {
                        t.split("::", 1)[0].replace("\\", "/")
                        for t in next_res.failed_tests
                        if "::" in t
                    }
                    unprotected_failing_tests = sorted(failing_test_files - protected_files)
                    only_source_edited = bool(round_changed_files) and all(
                        not is_test_path(p) for p in round_changed_files
                    )
                    if not regressed and only_source_edited and unprotected_failing_tests:
                        extra_hint = (
                            f"CRITICAL: Patching source file(s) [{edited_desc}] did NOT resolve the exact same "
                            f"failure in non-protected self-test file(s) {unprotected_failing_tests}. "
                            "Do NOT re-patch the same source lines; instead trace the failing test's setup, "
                            "clock/state transitions, and assertions step-by-step against the Original Specification "
                            "and fix the test if the test itself is wrong."
                        )
                    else:
                        extra_hint = (
                            "Do NOT repeat that edit; try a fundamentally different root-cause hypothesis."
                        )
                    note = (
                        f"Round {r} rolled back due to {reason}; "
                        f"failed tests: {', '.join(next_res.failed_tests[:4]) or 'collection/runtime error'}; "
                        f"attempted edits: [{edited_desc}]{rationale_part}. "
                        f"{extra_hint}"
                    )
                    negative_memory.append(note)
                    emit(EventType.NEGATIVE_MEMORY_ADDED, {"note": note})
                else:
                    if next_res.passed_count >= best_passed_count:
                        best_passed_count = next_res.passed_count
                        best_cp = workspace.save_checkpoint(f"fix_r{r}")
                        emit(
                            EventType.CHECKPOINT_SAVED,
                            {"checkpoint_id": best_cp, "passed_count": best_passed_count},
                        )
                    test_res = next_res

            tests_passed = False
            return False

        try:
            # --- PROFILE: DIRECT (Single-shot baseline) ---
            if cfg.profile == AgentProfile.DIRECT:
                transition(Phase.IMPLEMENT, "Direct single-shot baseline")
                direct_policy = ToolPolicy(
                    allowed_permissions={ToolPermission.READ, ToolPermission.WRITE},
                    protected_files=protected_files,
                    forbid_test_writes=True,
                )
                run_agent_loop(
                    system_prompt=IMPLEMENT_SYSTEM,
                    user_prompt=build_implement_prompt(
                        task, PlanSpec(summary=task.title, target_files=task.target_files)
                    ),
                    policy=direct_policy,
                    max_steps=min(4, cfg.max_tool_steps_per_phase),
                )
                transition(Phase.VERIFY, "Single verification pass")
                tests_passed = run_verify().passed

            # --- PROFILES: DEV_ONLY / STANDARD_DTF / MUTFORGE ---
            else:
                # 1. PLAN (read-only)
                transition(Phase.PLAN, "Inspect repository and design plan")
                plan_policy = ToolPolicy(allowed_permissions={ToolPermission.READ})
                plan_text = run_agent_loop(
                    system_prompt=PLAN_SYSTEM,
                    user_prompt=build_plan_prompt(task),
                    policy=plan_policy,
                    max_steps=min(6, cfg.max_tool_steps_per_phase),
                )
                plan = _extract_plan_spec(plan_text, task)

                # 2. IMPLEMENT
                transition(Phase.IMPLEMENT, "Implement planned source changes")
                impl_policy = ToolPolicy(
                    allowed_permissions={ToolPermission.READ, ToolPermission.WRITE},
                    protected_files=protected_files,
                    forbid_test_writes=True,
                )
                run_agent_loop(
                    system_prompt=IMPLEMENT_SYSTEM,
                    user_prompt=build_implement_prompt(task, plan),
                    policy=impl_policy,
                    max_steps=cfg.max_tool_steps_per_phase,
                )
                cp_impl = workspace.save_checkpoint("post_implement")
                emit(EventType.CHECKPOINT_SAVED, {"checkpoint_id": cp_impl})

                # 3. TEST_GEN (skipped for DEV_ONLY ablation)
                if cfg.profile in {AgentProfile.STANDARD_DTF, AgentProfile.MUTFORGE}:
                    transition(Phase.TEST_GEN, "Generate spec-driven unit/regression tests")
                    test_policy = ToolPolicy(
                        allowed_permissions={ToolPermission.READ, ToolPermission.WRITE},
                        protected_files=protected_files,
                        only_test_writes=True,
                    )
                    existing_files = [
                        p.relative_to(workspace.root).as_posix() for p in workspace.iter_files()
                    ]
                    run_agent_loop(
                        system_prompt=TEST_GEN_SYSTEM,
                        user_prompt=build_test_gen_prompt(task, plan, existing_files),
                        policy=test_policy,
                        max_steps=cfg.max_tool_steps_per_phase,
                    )
                    cp_tests = workspace.save_checkpoint("post_test_gen")
                    emit(EventType.CHECKPOINT_SAVED, {"checkpoint_id": cp_tests})

                # 4. VERIFY & FIX
                if cfg.profile == AgentProfile.DEV_ONLY:
                    transition(Phase.VERIFY, "Verify without self-test loop")
                    tests_passed = run_verify().passed
                else:
                    run_verify_and_fix_loop()

                # 5. MUTATION GATE + CO-EVOLVE (MutForge flagship loop)
                if cfg.profile == AgentProfile.MUTFORGE and tests_passed:
                    mut_engine = DiffScopedMutationEngine(
                        workspace=workspace,
                        sandbox=self.sandbox,
                        max_mutants=cfg.max_mutants_per_round,
                        mutant_timeout_seconds=cfg.mutant_timeout_seconds,
                    )
                    for co_round in range(0, cfg.max_co_evolve_rounds + 1):
                        transition(
                            Phase.MUTATION_GATE,
                            f"Evaluate diff-scoped AST mutants (pass {co_round + 1})",
                        )
                        mut_report: MutationReport = mut_engine.evaluate(
                            since_checkpoint=workspace.baseline_id,
                            fallback_target_files=task.target_files,
                        )
                        emit(EventType.MUTATION_RESULT, mut_report.model_dump())
                        if initial_mutation_score is None:
                            initial_mutation_score = mut_report.mutation_score
                        final_mutation_score = mut_report.mutation_score

                        if (
                            mut_report.total_mutants == 0
                            or mut_report.mutation_score >= cfg.mutation_score_threshold
                            or not mut_report.survived_mutants
                            or co_round == cfg.max_co_evolve_rounds
                        ):
                            break

                        # Save pre-co-evolution green checkpoint so we can roll back if co-evolution breaks tests
                        green_cp = workspace.save_checkpoint(f"pre_coevolve_{co_round + 1}")
                        emit(EventType.CHECKPOINT_SAVED, {"checkpoint_id": green_cp})

                        metrics["co_evolve_rounds"] += 1
                        transition(
                            Phase.CO_EVOLVE,
                            f"Adversarial co-evolution round {co_round + 1} "
                            f"(score={mut_report.mutation_score:.1%}, survived={mut_report.survived})",
                        )
                        challenge = format_adversarial_challenge(
                            mut_report, max_challenges=cfg.max_challenges_per_round
                        )
                        co_policy = ToolPolicy(
                            allowed_permissions={ToolPermission.READ, ToolPermission.WRITE},
                            protected_files=protected_files,
                        )
                        run_agent_loop(
                            system_prompt=CO_EVOLVE_SYSTEM,
                            user_prompt=build_co_evolve_prompt(task, challenge, co_round + 1),
                            policy=co_policy,
                            max_steps=cfg.max_tool_steps_per_phase,
                        )

                        # Re-verify; allow quick repair, otherwise roll back to last green checkpoint
                        ok = run_verify_and_fix_loop()
                        if not ok and cfg.enable_rollback:
                            workspace.rollback(green_cp)
                            tests_passed = True
                            metrics["rollbacks"] += 1
                            emit(
                                EventType.CHECKPOINT_ROLLBACK,
                                {
                                    "checkpoint_id": green_cp,
                                    "reason": "co-evolution broke test suite; restored last green checkpoint",
                                },
                            )
                            review_notes.append(
                                f"Co-evolution round {co_round + 1} rolled back to preserve green test suite."
                            )
                            break

            # 6. REVIEW GATE
            transition(Phase.REVIEW_GATE, "Audit diff, test integrity, and metrics")
            changed_files = workspace.get_changed_files()
            tampered = sorted(set(changed_files) & protected_files)
            if tampered:
                review_notes.append(f"WARNING: protected tests changed: {tampered}")
            else:
                review_notes.append("Test integrity guard passed: no protected tests were altered.")

            if initial_mutation_score is not None and final_mutation_score is not None:
                review_notes.append(
                    f"Diff-Scoped Mutation Score: {initial_mutation_score:.1%} -> {final_mutation_score:.1%}."
                )

            final_phase = Phase.COMPLETED if tests_passed else Phase.FAILED
            transition(final_phase, "Workflow finished")

            summary = RunSummary(
                run_id=run_id,
                task_id=task.task_id,
                profile=cfg.profile,
                model=cfg.model,
                status="completed" if tests_passed else "failed",
                final_phase=final_phase,
                tests_passed=tests_passed,
                initial_mutation_score=initial_mutation_score,
                final_mutation_score=final_mutation_score,
                fix_rounds=metrics["fix_rounds"],
                co_evolve_rounds=metrics["co_evolve_rounds"],
                rollbacks=metrics["rollbacks"],
                total_llm_calls=metrics["llm_calls"],
                total_tool_calls=metrics["tool_calls"],
                total_tokens=metrics["total_tokens"],
                cache_hit_tokens=metrics["cache_hit_tokens"],
                estimated_cost_usd=metrics["cost_usd"],
                duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
                changed_files=changed_files,
                review_notes=review_notes,
            )
            emit(EventType.RUN_FINISHED, summary.model_dump())
            if self.store is not None:
                self.store.finish_run(summary)
            return summary

        except Exception as exc:
            emit(EventType.ERROR, {"error": str(exc)})
            transition(Phase.FAILED, f"Unhandled error: {exc}")
            summary = RunSummary(
                run_id=run_id,
                task_id=task.task_id,
                profile=cfg.profile,
                model=cfg.model,
                status="failed",
                final_phase=Phase.FAILED,
                tests_passed=False,
                initial_mutation_score=initial_mutation_score,
                final_mutation_score=final_mutation_score,
                fix_rounds=metrics["fix_rounds"],
                co_evolve_rounds=metrics["co_evolve_rounds"],
                rollbacks=metrics["rollbacks"],
                total_llm_calls=metrics["llm_calls"],
                total_tool_calls=metrics["tool_calls"],
                total_tokens=metrics["total_tokens"],
                cache_hit_tokens=metrics["cache_hit_tokens"],
                estimated_cost_usd=metrics["cost_usd"],
                duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
                changed_files=workspace.get_changed_files(),
                review_notes=review_notes,
                error=str(exc),
            )
            emit(EventType.RUN_FINISHED, summary.model_dump())
            if self.store is not None:
                self.store.finish_run(summary)
            return summary

    def _resolve_protected_tests(
        self,
        workspace: WorkspaceManager,
        task: TaskSpec,
        cfg: RunConfig,
    ) -> set[str]:
        if not cfg.protect_existing_tests:
            return set()
        protected = {p.replace("\\", "/").lstrip("./") for p in task.protected_test_files}
        for path in workspace.iter_files():
            rel = path.relative_to(workspace.root).as_posix()
            if is_test_path(rel):
                protected.add(rel)
        return protected
