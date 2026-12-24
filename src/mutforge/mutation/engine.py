"""Diff-scoped mutation execution engine and adversarial challenge prompt builder."""

from __future__ import annotations

import time

from mutforge.mutation.mutator import OPERATOR_PRIORITY, generate_mutants_for_source
from mutforge.protocol.models import MutantRecord, MutantStatus, MutationReport
from mutforge.sandbox.runner import SandboxBackend
from mutforge.sandbox.workspace import WorkspaceManager
from mutforge.tools.registry import is_test_path


class DiffScopedMutationEngine:
    """Evaluates diff-scoped AST mutants against the workspace test suite safely."""

    def __init__(
        self,
        workspace: WorkspaceManager,
        sandbox: SandboxBackend,
        max_mutants: int = 16,
        mutant_timeout_seconds: float = 10.0,
    ) -> None:
        self.workspace = workspace
        self.sandbox = sandbox
        self.max_mutants = max_mutants
        self.mutant_timeout_seconds = mutant_timeout_seconds

    def evaluate(
        self,
        since_checkpoint: str | None = None,
        fallback_target_files: list[str] | None = None,
    ) -> MutationReport:
        t0 = time.perf_counter()
        changed_lines_map = self.workspace.get_changed_lines(since_checkpoint=since_checkpoint)

        # Scope strictly to modified non-test Python files.
        target_map: dict[str, set[int] | None] = {
            rel: lines
            for rel, lines in changed_lines_map.items()
            if rel.endswith(".py") and not is_test_path(rel)
        }
        if not target_map and fallback_target_files:
            for rel in fallback_target_files:
                norm = rel.replace("\\", "/")
                if norm.endswith(".py") and not is_test_path(norm):
                    path = self.workspace.resolve_path(norm)
                    if path.exists():
                        target_map[norm] = None

        if not target_map:
            return MutationReport(
                total_mutants=0,
                mutation_score=1.0,
                duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
                changed_files=[],
                mutants=[],
            )

        per_file_budget = max(4, self.max_mutants // max(1, len(target_map)))
        all_candidates = []
        for rel, lines in target_map.items():
            path = self.workspace.resolve_path(rel)
            if not path.exists():
                continue
            source = path.read_text(encoding="utf-8")
            all_candidates.extend(
                generate_mutants_for_source(
                    file_path=rel,
                    source=source,
                    changed_lines=lines,
                    max_mutants=per_file_budget,
                )
            )
        all_candidates = all_candidates[: self.max_mutants]

        records: list[MutantRecord] = []
        for idx, cand in enumerate(all_candidates, start=1):
            mutant_id = f"M{idx:03d}"
            target_path = self.workspace.resolve_path(cand.file_path)
            original_bytes = target_path.read_bytes()
            m_t0 = time.perf_counter()
            try:
                target_path.write_text(cand.mutated_source, encoding="utf-8")
                res = self.sandbox.run_pytest(
                    self.workspace.root,
                    args=["-m", "pytest", "-x", "-q", "--tb=no"],
                    timeout_seconds=self.mutant_timeout_seconds,
                )
                m_dur = round((time.perf_counter() - m_t0) * 1000.0, 2)
                if res.exit_code == 124:
                    status = MutantStatus.TIMEOUT
                    killing_test = "timeout"
                elif not res.passed:
                    status = MutantStatus.KILLED
                    killing_test = res.failed_tests[0] if res.failed_tests else "pytest_failure"
                else:
                    status = MutantStatus.SURVIVED
                    killing_test = None
            except Exception:
                m_dur = round((time.perf_counter() - m_t0) * 1000.0, 2)
                status = MutantStatus.ERROR
                killing_test = None
            finally:
                # Always restore exact original bytes, even on timeout or exception.
                target_path.write_bytes(original_bytes)

            records.append(
                MutantRecord(
                    mutant_id=mutant_id,
                    file_path=cand.file_path,
                    function_name=cand.function_name,
                    line_number=cand.line_number,
                    operator=cand.operator,
                    original_code=cand.original_code,
                    mutated_code=cand.mutated_code,
                    status=status,
                    killing_test=killing_test,
                    duration_ms=m_dur,
                )
            )

        killed = sum(1 for r in records if r.status == MutantStatus.KILLED)
        survived = sum(1 for r in records if r.status == MutantStatus.SURVIVED)
        timeouts = sum(1 for r in records if r.status == MutantStatus.TIMEOUT)
        errors = sum(1 for r in records if r.status == MutantStatus.ERROR)
        valid = killed + survived + timeouts
        score = round((killed + timeouts) / valid, 4) if valid > 0 else 1.0

        return MutationReport(
            total_mutants=len(records),
            killed=killed,
            survived=survived,
            timeouts=timeouts,
            errors=errors,
            mutation_score=score,
            duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
            changed_files=sorted(target_map.keys()),
            mutants=records,
        )


def format_adversarial_challenge(report: MutationReport, max_challenges: int = 3) -> str:
    """Turn highest-signal survived mutants into a falsifiable spec challenge prompt."""
    survived = sorted(
        report.survived_mutants,
        key=lambda m: (OPERATOR_PRIORITY.get(m.operator, 99), m.line_number),
    )[:max_challenges]

    lines = [
        f"MUTATION GATE ALERT: Current Diff-Scoped Mutation Score is "
        f"{report.mutation_score:.1%} ({report.killed}/{report.total_mutants} killed, "
        f"{report.survived} survived).",
        "",
        "All existing tests STILL PASSED even when the following semantic faults were injected:",
    ]
    for m in survived:
        lines.append(
            f"- [{m.mutant_id}] {m.file_path}:{m.line_number} in `{m.function_name}` "
            f"({m.operator}):\n"
            f"    Original: `{m.original_code}`\n"
            f"    Mutated : `{m.mutated_code}`"
        )
    lines.extend(
        [
            "",
            "Re-check the ORIGINAL SPECIFICATION carefully for each survived mutant:",
            "1. If the original code is correct per spec, your test suite has a blind spot -> "
            "ADD focused boundary/edge-case unit tests that FAIL on the mutated behavior and PASS on the correct behavior.",
            "2. If the mutant reveals that the original implementation itself is buggy or misses an edge case -> "
            "FIX the source code AND add a test locking in the spec behavior.",
            "Do NOT weaken or delete existing assertions.",
        ]
    )
    return "\n".join(lines)
