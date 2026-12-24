"""Strongly typed tools with phase-scoped security policy and 3-tier tolerant patching."""

from __future__ import annotations

import ast
import re
import time
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

from mutforge.protocol.models import ToolCallRequest, ToolResult
from mutforge.sandbox.runner import SandboxBackend
from mutforge.sandbox.workspace import PathEscapeError, WorkspaceManager


class ToolPermission(StrEnum):
    READ = "read"
    WRITE = "write"
    EXEC = "exec"


@dataclass
class ToolPolicy:
    """Enforces phase isolation and protects existing repository tests from tampering."""

    allowed_permissions: set[ToolPermission] = field(
        default_factory=lambda: {ToolPermission.READ, ToolPermission.WRITE, ToolPermission.EXEC}
    )
    protected_files: set[str] = field(default_factory=set)
    only_test_writes: bool = False
    forbid_test_writes: bool = False
    max_output_chars: int = 4000


def is_test_path(rel_path: str) -> bool:
    norm = rel_path.replace("\\", "/").lower()
    parts = norm.split("/")
    filename = parts[-1]
    return (
        "tests" in parts[:-1]
        or filename.startswith("test_")
        or filename.endswith("_test.py")
        or filename == "conftest.py"
    )


def _validate_python_syntax(rel_path: str, content: str) -> str | None:
    if not rel_path.endswith(".py"):
        return None
    try:
        ast.parse(content, filename=rel_path)
        return None
    except SyntaxError as exc:
        return f"SyntaxError in {rel_path} at line {exc.lineno}: {exc.msg}"


def apply_tolerant_patch(content: str, old_text: str, new_text: str) -> tuple[str | None, str]:
    """Apply a search-and-replace patch using a 3-tier matching cascade.

    Returns (updated_content, strategy_or_error).
    """
    if not old_text:
        return None, "old_text must be non-empty"

    # Tier 1: Exact unique substring match
    count = content.count(old_text)
    if count == 1:
        return content.replace(old_text, new_text, 1), "exact"
    if count > 1:
        return None, f"old_text matched {count} times; provide more surrounding lines"

    # Normalize CRLF -> LF for line-based matching
    norm_content = content.replace("\r\n", "\n")
    norm_old = old_text.replace("\r\n", "\n")
    norm_new = new_text.replace("\r\n", "\n")

    if norm_content.count(norm_old) == 1:
        return norm_content.replace(norm_old, norm_new, 1), "crlf_normalized"

    # Tier 2: Line-level rstrip match
    content_lines = norm_content.splitlines(keepends=True)
    old_lines = norm_old.splitlines()
    new_lines = norm_new.splitlines()

    if not old_lines:
        return None, "old_text contains no lines"

    def _find_window(transform) -> list[int]:
        target = [transform(line) for line in old_lines]
        haystack = [transform(line.rstrip("\n")) for line in content_lines]
        hits: list[int] = []
        n = len(target)
        for i in range(0, len(haystack) - n + 1):
            if haystack[i : i + n] == target:
                hits.append(i)
        return hits

    hits = _find_window(lambda s: s.rstrip())
    if len(hits) == 1:
        idx = hits[0]
        replacement = "\n".join(new_lines) + ("\n" if content_lines[idx + len(old_lines) - 1].endswith("\n") else "")
        updated = "".join(content_lines[:idx]) + replacement + "".join(content_lines[idx + len(old_lines) :])
        return updated, "rstrip_line_match"

    # Tier 3: Indentation-adjusted stripped line match
    hits = _find_window(lambda s: s.strip())
    if len(hits) == 1:
        idx = hits[0]
        first_src_line = content_lines[idx].rstrip("\n")
        first_old_line = old_lines[0]
        src_indent = len(first_src_line) - len(first_src_line.lstrip(" "))
        old_indent = len(first_old_line) - len(first_old_line.lstrip(" "))
        delta = src_indent - old_indent

        reindented: list[str] = []
        for line in new_lines:
            if not line.strip():
                reindented.append("")
            elif delta >= 0:
                reindented.append((" " * delta) + line)
            else:
                reindented.append(line[min(len(line) - len(line.lstrip(" ")), -delta) :])
        suffix = "\n" if content_lines[idx + len(old_lines) - 1].endswith("\n") else ""
        updated = (
            "".join(content_lines[:idx])
            + "\n".join(reindented)
            + suffix
            + "".join(content_lines[idx + len(old_lines) :])
        )
        return updated, "indent_normalized"

    return None, "old_text not found in file (tried exact, rstrip, and indent-normalized matching)"


TOOL_SCHEMAS: dict[str, tuple[ToolPermission, dict[str, Any]]] = {
    "list_files": (
        ToolPermission.READ,
        {
            "type": "function",
            "function": {
                "name": "list_files",
                "description": "List files inside the workspace directory.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "subdir": {
                            "type": "string",
                            "description": "Optional relative subdirectory to list (default '.').",
                        }
                    },
                    "required": [],
                },
            },
        },
    ),
    "search_code": (
        ToolPermission.READ,
        {
            "type": "function",
            "function": {
                "name": "search_code",
                "description": "Search for a text or regex pattern across workspace files.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "query": {"type": "string", "description": "Substring or regex to find."},
                        "max_results": {
                            "type": "integer",
                            "description": "Maximum matches to return (default 20).",
                        },
                    },
                    "required": ["query"],
                },
            },
        },
    ),
    "read_file": (
        ToolPermission.READ,
        {
            "type": "function",
            "function": {
                "name": "read_file",
                "description": "Read a file with 1-indexed line numbers.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "path": {"type": "string", "description": "Relative file path."},
                        "start_line": {"type": "integer", "description": "1-indexed start line."},
                        "end_line": {"type": "integer", "description": "1-indexed end line."},
                    },
                    "required": ["path"],
                },
            },
        },
    ),
    "write_file": (
        ToolPermission.WRITE,
        {
            "type": "function",
            "function": {
                "name": "write_file",
                "description": "Create or overwrite a file (runs AST syntax check for .py files).",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "path": {"type": "string", "description": "Relative file path."},
                        "content": {"type": "string", "description": "Full file contents."},
                    },
                    "required": ["path", "content"],
                },
            },
        },
    ),
    "apply_patch": (
        ToolPermission.WRITE,
        {
            "type": "function",
            "function": {
                "name": "apply_patch",
                "description": "Replace a unique snippet in an existing file using tolerant matching and AST syntax validation.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "path": {"type": "string", "description": "Relative file path."},
                        "old_text": {"type": "string", "description": "Existing snippet to replace."},
                        "new_text": {"type": "string", "description": "Replacement code."},
                    },
                    "required": ["path", "old_text", "new_text"],
                },
            },
        },
    ),
    "run_pytest": (
        ToolPermission.EXEC,
        {
            "type": "function",
            "function": {
                "name": "run_pytest",
                "description": "Execute pytest inside the isolated sandbox and return compressed test diagnostics.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "target": {
                            "type": "string",
                            "description": "Optional specific test file or node ID.",
                        }
                    },
                    "required": [],
                },
            },
        },
    ),
}


class ToolRegistry:
    """Executes policy-checked tools against a WorkspaceManager and SandboxBackend."""

    def __init__(
        self,
        workspace: WorkspaceManager,
        sandbox: SandboxBackend,
        test_timeout_seconds: float = 30.0,
    ) -> None:
        self.workspace = workspace
        self.sandbox = sandbox
        self.test_timeout_seconds = test_timeout_seconds

    def get_openai_schemas(self, policy: ToolPolicy) -> list[dict[str, Any]]:
        schemas: list[dict[str, Any]] = []
        for _name, (perm, schema) in TOOL_SCHEMAS.items():
            if perm in policy.allowed_permissions:
                schemas.append(schema)
        return schemas

    def _check_write_policy(self, rel_path: str, policy: ToolPolicy) -> str | None:
        norm = rel_path.replace("\\", "/").lstrip("./")
        if norm in policy.protected_files:
            return (
                f"Policy violation: '{norm}' is a protected pre-existing test file and cannot be modified."
            )
        if policy.only_test_writes and not is_test_path(norm):
            return f"Policy violation: current phase only permits writing test files, not '{norm}'."
        if policy.forbid_test_writes and is_test_path(norm):
            return f"Policy violation: current phase forbids modifying test file '{norm}'."
        return None

    def execute(self, call: ToolCallRequest, policy: ToolPolicy) -> ToolResult:
        t0 = time.perf_counter()
        if call.name not in TOOL_SCHEMAS:
            return ToolResult(
                call_id=call.id,
                name=call.name,
                ok=False,
                error=f"Unknown tool: {call.name}",
            )

        required_perm, _ = TOOL_SCHEMAS[call.name]
        if required_perm not in policy.allowed_permissions:
            return ToolResult(
                call_id=call.id,
                name=call.name,
                ok=False,
                error=f"Tool '{call.name}' requires permission '{required_perm.value}', which is disabled in this phase.",
            )

        try:
            output, metadata = self._dispatch(call.name, call.arguments, policy)
            truncated = False
            if len(output) > policy.max_output_chars:
                output = output[: policy.max_output_chars] + "\n... [output truncated]"
                truncated = True
            return ToolResult(
                call_id=call.id,
                name=call.name,
                ok=True,
                output=output,
                truncated=truncated,
                duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
                metadata=metadata,
            )
        except (PathEscapeError, PermissionError, ValueError, FileNotFoundError) as exc:
            return ToolResult(
                call_id=call.id,
                name=call.name,
                ok=False,
                error=str(exc),
                duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
            )
        except Exception as exc:  # pragma: no cover - defensive fallback
            return ToolResult(
                call_id=call.id,
                name=call.name,
                ok=False,
                error=f"Unexpected tool error: {exc}",
                duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
            )

    def _dispatch(
        self, name: str, args: dict[str, Any], policy: ToolPolicy
    ) -> tuple[str, dict[str, Any]]:
        if name == "list_files":
            subdir = str(args.get("subdir") or ".")
            base = self.workspace.resolve_path(subdir)
            if not base.exists():
                raise FileNotFoundError(f"Directory not found: {subdir}")
            rels = [
                p.relative_to(self.workspace.root).as_posix()
                for p in self.workspace.iter_files()
                if base == self.workspace.root or base in p.parents
            ]
            return "\n".join(rels) if rels else "(empty workspace)", {"count": len(rels)}

        if name == "search_code":
            query = str(args.get("query") or "")
            if not query:
                raise ValueError("query must be non-empty")
            max_results = min(50, max(1, int(args.get("max_results") or 20)))
            try:
                pattern = re.compile(query)
            except re.error:
                pattern = re.compile(re.escape(query))
            matches: list[str] = []
            for path in self.workspace.iter_files():
                try:
                    lines = path.read_text(encoding="utf-8").splitlines()
                except UnicodeDecodeError:
                    continue
                rel = path.relative_to(self.workspace.root).as_posix()
                for lineno, line in enumerate(lines, start=1):
                    if pattern.search(line):
                        matches.append(f"{rel}:{lineno}: {line.strip()}")
                        if len(matches) >= max_results:
                            return "\n".join(matches), {"matches": len(matches), "capped": True}
            return "\n".join(matches) if matches else "No matches found.", {
                "matches": len(matches),
                "capped": False,
            }

        if name == "read_file":
            rel_path = str(args.get("path") or "")
            if not rel_path:
                raise ValueError("path is required")
            target = self.workspace.resolve_path(rel_path)
            if not target.exists() or not target.is_file():
                raise FileNotFoundError(f"File not found: {rel_path}")
            lines = target.read_text(encoding="utf-8").splitlines()
            start = max(1, int(args.get("start_line") or 1))
            end = min(len(lines), int(args.get("end_line") or (start + 199)))
            rendered = [f"{i:4d} | {lines[i - 1]}" for i in range(start, end + 1)]
            header = f"# {rel_path} (lines {start}-{end} of {len(lines)})"
            return header + "\n" + "\n".join(rendered), {"total_lines": len(lines)}

        if name == "write_file":
            rel_path = str(args.get("path") or "")
            content = str(args.get("content") or "")
            if not rel_path:
                raise ValueError("path is required")
            target = self.workspace.resolve_path(rel_path)
            norm = target.relative_to(self.workspace.root).as_posix()
            violation = self._check_write_policy(norm, policy)
            if violation:
                raise PermissionError(violation)
            syntax_err = _validate_python_syntax(norm, content)
            if syntax_err:
                raise ValueError(f"Write rejected due to syntax error: {syntax_err}")
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding="utf-8")
            return f"Wrote {norm} ({len(content.splitlines())} lines).", {"path": norm}

        if name == "apply_patch":
            rel_path = str(args.get("path") or "")
            old_text = str(args.get("old_text") or "")
            new_text = str(args.get("new_text") or "")
            if not rel_path:
                raise ValueError("path is required")
            target = self.workspace.resolve_path(rel_path)
            if not target.exists() or not target.is_file():
                raise FileNotFoundError(f"File not found: {rel_path}")
            norm = target.relative_to(self.workspace.root).as_posix()
            violation = self._check_write_policy(norm, policy)
            if violation:
                raise PermissionError(violation)
            original = target.read_text(encoding="utf-8")
            updated, strategy_or_err = apply_tolerant_patch(original, old_text, new_text)
            if updated is None:
                raise ValueError(f"Patch failed on {norm}: {strategy_or_err}")
            syntax_err = _validate_python_syntax(norm, updated)
            if syntax_err:
                raise ValueError(f"Patch rejected due to syntax error: {syntax_err}")
            target.write_text(updated, encoding="utf-8")
            return (
                f"Patched {norm} successfully (strategy={strategy_or_err}).",
                {"path": norm, "strategy": strategy_or_err},
            )

        if name == "run_pytest":
            target_arg = args.get("target")
            pytest_args = ["-m", "pytest", "-v", "--tb=short"]
            if target_arg:
                self.workspace.resolve_path(str(target_arg).split("::")[0])
                pytest_args.append(str(target_arg))
            result = self.sandbox.run_pytest(
                self.workspace.root,
                args=pytest_args,
                timeout_seconds=self.test_timeout_seconds,
            )
            status = "PASSED" if result.passed else "FAILED"
            summary = (
                f"pytest {status} (passed={result.passed_count}, failed={result.failed_count}, "
                f"errors={result.error_count}, duration={result.duration_ms}ms)\n"
                f"{result.compressed_output}"
            )
            return summary, result.model_dump(exclude={"raw_output"})

        raise ValueError(f"Unhandled tool: {name}")
