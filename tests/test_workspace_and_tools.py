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
