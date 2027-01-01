"""Unit tests for workspace isolation, checkpoints, tolerant patching, and tool policies."""

from pathlib import Path

import pytest

from mutforge.protocol.models import ToolCallRequest
from mutforge.sandbox.runner import LocalSubprocessSandbox
from mutforge.sandbox.workspace import PathEscapeError, WorkspaceManager
from mutforge.tools.registry import ToolPermission, ToolPolicy, ToolRegistry, apply_tolerant_patch


def test_workspace_path_escape_blocked(tmp_path: Path) -> None:
    ws = WorkspaceManager(tmp_path)
    with pytest.raises(PathEscapeError):
        ws.resolve_path("../outside.py")


def test_workspace_checkpoint_rollback_and_diff_lines(tmp_path: Path) -> None:
    src = tmp_path / "calc.py"
    src.write_text("def add(a, b):\n    return a + b\n", encoding="utf-8")

    ws = WorkspaceManager(tmp_path)
    src.write_text("def add(a, b):\n    if a < 0:\n        return b\n    return a + b\n", encoding="utf-8")
    extra = tmp_path / "temp_extra.py"
    extra.write_text("x = 1\n", encoding="utf-8")

    changed = ws.get_changed_lines()
    assert "calc.py" in changed
    assert 2 in changed["calc.py"]
    assert "temp_extra.py" in ws.get_changed_files()

    ws.rollback(ws.baseline_id)
    assert src.read_text(encoding="utf-8") == "def add(a, b):\n    return a + b\n"
    assert not extra.exists()


def test_apply_tolerant_patch_three_tiers() -> None:
    content = "class Foo:\n    def bar(self, x):\n        if x > 10:\n            return True\n        return False\n"

    # Tier 1: exact
    updated, strat = apply_tolerant_patch(content, "if x > 10:", "if x >= 10:")
    assert strat == "exact" and updated is not None and "if x >= 10:" in updated

    # Tier 3: indentation-adjusted snippet
    updated2, strat2 = apply_tolerant_patch(
        content,
        "if x > 10:\n    return True",
        "if x >= 10:\n    return True",
    )
    assert strat2 == "indent_normalized" and updated2 is not None
    assert "        if x >= 10:\n            return True" in updated2


def test_tool_policy_protects_existing_tests_and_validates_syntax(tmp_path: Path) -> None:
    (tmp_path / "app.py").write_text("def f(x):\n    return x + 1\n", encoding="utf-8")
    tests_dir = tmp_path / "tests"
    tests_dir.mkdir()
    (tests_dir / "test_existing.py").write_text("def test_ok():\n    assert True\n", encoding="utf-8")

    ws = WorkspaceManager(tmp_path)
    registry = ToolRegistry(ws, LocalSubprocessSandbox())

    # Protected test file cannot be overwritten
    policy = ToolPolicy(
        allowed_permissions={ToolPermission.READ, ToolPermission.WRITE},
        protected_files={"tests/test_existing.py"},
    )
    res_protected = registry.execute(
        ToolCallRequest(
            name="write_file",
            arguments={"path": "tests/test_existing.py", "content": "def test_ok():\n    pass\n"},
        ),
        policy,
    )
    assert not res_protected.ok
    assert "protected" in (res_protected.error or "").lower()

    # Syntax error is rejected and leaves app.py intact
    res_syntax = registry.execute(
        ToolCallRequest(
            name="apply_patch",
            arguments={"path": "app.py", "old_text": "return x + 1", "new_text": "return (x +"},
        ),
        policy,
    )
    assert not res_syntax.ok
    assert "syntaxerror" in (res_syntax.error or "").lower()
    assert (tmp_path / "app.py").read_text(encoding="utf-8") == "def f(x):\n    return x + 1\n"

    # Read-only policy rejects writes
    ro_policy = ToolPolicy(allowed_permissions={ToolPermission.READ})
    res_ro = registry.execute(
        ToolCallRequest(
            name="write_file",
            arguments={"path": "new.py", "content": "a = 1\n"},
        ),
        ro_policy,
    )
    assert not res_ro.ok
    assert "permission" in (res_ro.error or "").lower()


def test_pytest_parser_extracts_failed_tests_in_quiet_and_verbose_modes() -> None:
    sandbox = LocalSubprocessSandbox()
    quiet_out = (
        "..F.\n"
        "=== short test summary info ===\n"
        "FAILED test_semver.py::test_hyphen_inside_prerelease - AssertionError: 1766.123 != 1766.999\n"
        "1 failed, 3 passed in 0.12s\n"
    )
    quiet_out_later = (
        "..F.\n"
        "=== short test summary info ===\n"
        "FAILED test_semver.py::test_hyphen_inside_prerelease - AssertionError: 1799.456 != 1799.789\n"
        "1 failed, 3 passed in 0.15s\n"
    )
    res1 = sandbox._parse_result(1, quiet_out, 120.0)
    res2 = sandbox._parse_result(1, quiet_out_later, 150.0)
    assert res1.failed_tests == ["test_semver.py::test_hyphen_inside_prerelease"]
    assert res1.passed_count == 3 and res1.failed_count == 1
    assert res1.failure_signature == res2.failure_signature

    verbose_out = (
        "test_cache.py::test_ok PASSED [ 50%]\n"
        "test_cache.py::test_ttl FAILED [100%]\n"
        "FAILED test_cache.py::test_ttl - AssertionError\n"
        "1 failed, 1 passed in 0.10s\n"
    )
    res3 = sandbox._parse_result(1, verbose_out, 100.0)
    assert res3.passed_tests == ["test_cache.py::test_ok"]
    assert res3.failed_tests == ["test_cache.py::test_ttl"]
    assert "passed verbose test lines omitted" in res3.compressed_output
    assert "test_cache.py::test_ttl" in res3.compressed_output
