"""Unit tests for the Diff-Scoped Python AST Mutation Engine."""

from pathlib import Path

from mutforge.mutation.engine import DiffScopedMutationEngine, format_adversarial_challenge
from mutforge.mutation.mutator import generate_mutants_for_source
from mutforge.protocol.models import MutantStatus
from mutforge.sandbox.runner import LocalSubprocessSandbox
from mutforge.sandbox.workspace import WorkspaceManager


def test_generate_mutants_respects_diff_changed_lines() -> None:
    source = (
        "def unchanged(a, b):\n"
        "    return a + b\n"
        "\n"
        "def modified(x, limit):\n"
        "    if x >= limit:\n"
        "        return True\n"
        "    return False\n"
    )
    # Only lines 5-6 changed
    mutants = generate_mutants_for_source("mod.py", source, changed_lines={5, 6}, max_mutants=10)
    assert mutants
    assert all(m.line_number in {5, 6} for m in mutants)
    assert all(m.function_name == "modified" for m in mutants)
    assert any(m.operator == "COMP_BOUNDARY" and "<" in m.mutated_code or ">" in m.mutated_code for m in mutants)


def test_mutation_engine_detects_weak_tests_and_restores_source(tmp_path: Path) -> None:
    src_file = tmp_path / "pricing.py"
    src_file.write_text("# placeholder\n", encoding="utf-8")
    ws = WorkspaceManager(tmp_path)

    # Implement boundary function after baseline checkpoint so diff picks it up
    impl = (
        "def qualifies_discount(amount: int) -> bool:\n"
        "    if amount >= 100:\n"
        "        return True\n"
        "    return False\n"
    )
    src_file.write_text(impl, encoding="utf-8")

    # Weak test: checks 50 and 150, misses exact boundary 100!
    test_file = tmp_path / "test_pricing.py"
    test_file.write_text(
        "from pricing import qualifies_discount\n\n"
        "def test_basic():\n"
        "    assert qualifies_discount(50) is False\n"
        "    assert qualifies_discount(150) is True\n",
        encoding="utf-8",
    )

    engine = DiffScopedMutationEngine(ws, LocalSubprocessSandbox(), max_mutants=10)
    weak_report = engine.evaluate()

    # Source must be byte-identical after mutation runs
    assert src_file.read_text(encoding="utf-8") == impl
    assert weak_report.total_mutants > 0
    # The `>=` -> `>` boundary mutant MUST survive weak tests
    assert any(
        m.operator == "COMP_BOUNDARY" and m.status == MutantStatus.SURVIVED
        for m in weak_report.mutants
    )

    challenge = format_adversarial_challenge(weak_report)
    assert "MUTATION GATE ALERT" in challenge
    assert "COMP_BOUNDARY" in challenge

    # Now add the boundary assertion at amount == 100
    test_file.write_text(
        "from pricing import qualifies_discount\n\n"
        "def test_basic():\n"
        "    assert qualifies_discount(50) is False\n"
        "    assert qualifies_discount(100) is True\n"
        "    assert qualifies_discount(150) is True\n",
        encoding="utf-8",
    )
    strong_report = engine.evaluate()
    assert strong_report.mutation_score > weak_report.mutation_score
    assert all(
        m.status == MutantStatus.KILLED
        for m in strong_report.mutants
        if m.operator == "COMP_BOUNDARY"
    )
