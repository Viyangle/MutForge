"""Safe workspace access, in-memory/file checkpoint snapshots, and diff computation."""

from __future__ import annotations

import difflib
from dataclasses import dataclass
from pathlib import Path

IGNORED_DIRS = {
    ".git",
    "__pycache__",
    ".pytest_cache",
    ".ruff_cache",
    ".mypy_cache",
    ".venv",
    "venv",
    ".mutforge",
    "node_modules",
}


class PathEscapeError(PermissionError):
    """Raised when an operation tries to access a path outside the workspace root."""


@dataclass(frozen=True)
class Checkpoint:
    checkpoint_id: str
    label: str
    files: dict[str, bytes]


class WorkspaceManager:
    """Manages path isolation, lightweight snapshots, rollback, and line-level diffs."""

    def __init__(self, root: str | Path) -> None:
        self.root = Path(root).resolve()
        if not self.root.exists() or not self.root.is_dir():
            raise FileNotFoundError(f"Workspace directory does not exist: {self.root}")
        self._checkpoints: dict[str, Checkpoint] = {}
        self._counter = 0
        self.baseline_id = self.save_checkpoint("baseline")

    def resolve_path(self, rel_path: str) -> Path:
        candidate = (self.root / rel_path).resolve()
        try:
            candidate.relative_to(self.root)
        except ValueError as exc:
            raise PathEscapeError(f"Path escapes workspace root: {rel_path}") from exc
        return candidate

    def normalize_rel(self, path: str | Path) -> str:
        resolved = self.resolve_path(str(path)) if not isinstance(path, Path) else path.resolve()
        return resolved.relative_to(self.root).as_posix()

    def iter_files(self) -> list[Path]:
        files: list[Path] = []
        for path in sorted(self.root.rglob("*")):
            if not path.is_file():
                continue
            rel_parts = path.relative_to(self.root).parts
            if any(part in IGNORED_DIRS for part in rel_parts):
                continue
            files.append(path)
        return files

    def _capture_state(self) -> dict[str, bytes]:
        state: dict[str, bytes] = {}
        for path in self.iter_files():
            rel = path.relative_to(self.root).as_posix()
            state[rel] = path.read_bytes()
        return state

    def save_checkpoint(self, label: str) -> str:
        self._counter += 1
        cp_id = f"cp_{self._counter:03d}_{label}"
        self._checkpoints[cp_id] = Checkpoint(
            checkpoint_id=cp_id,
            label=label,
            files=self._capture_state(),
        )
        return cp_id

    def rollback(self, checkpoint_id: str) -> None:
        if checkpoint_id not in self._checkpoints:
            raise KeyError(f"Unknown checkpoint_id: {checkpoint_id}")
        target = self._checkpoints[checkpoint_id].files
        current = self._capture_state()

        # Remove files created after the checkpoint
        for rel in set(current) - set(target):
            target_path = self.resolve_path(rel)
            if target_path.exists():
                target_path.unlink()

        # Restore modified or deleted files
        for rel, content in target.items():
            if current.get(rel) != content:
                target_path = self.resolve_path(rel)
                target_path.parent.mkdir(parents=True, exist_ok=True)
                target_path.write_bytes(content)

    def get_changed_files(self, since_checkpoint: str | None = None) -> list[str]:
        base_id = since_checkpoint or self.baseline_id
        base = self._checkpoints[base_id].files
        current = self._capture_state()
        changed = [
            rel
            for rel in sorted(set(base) | set(current))
            if base.get(rel) != current.get(rel)
        ]
        return changed

    def get_changed_lines(self, since_checkpoint: str | None = None) -> dict[str, set[int]]:
        """Return 1-indexed added/modified line numbers per changed text file."""
        base_id = since_checkpoint or self.baseline_id
        base = self._checkpoints[base_id].files
        current = self._capture_state()
        changed_lines: dict[str, set[int]] = {}

        for rel in sorted(current):
            old_bytes = base.get(rel, b"")
            new_bytes = current[rel]
            if old_bytes == new_bytes:
                continue
            try:
                old_lines = old_bytes.decode("utf-8").splitlines()
                new_lines = new_bytes.decode("utf-8").splitlines()
            except UnicodeDecodeError:
                continue

            matcher = difflib.SequenceMatcher(None, old_lines, new_lines)
            lines: set[int] = set()
            for tag, _i1, _i2, j1, j2 in matcher.get_opcodes():
                if tag in {"replace", "insert"}:
                    lines.update(range(j1 + 1, j2 + 1))
            if lines:
                changed_lines[rel] = lines
        return changed_lines

    def get_unified_diff(self, since_checkpoint: str | None = None) -> str:
        base_id = since_checkpoint or self.baseline_id
        base = self._checkpoints[base_id].files
        current = self._capture_state()
        chunks: list[str] = []

        for rel in sorted(set(base) | set(current)):
            if base.get(rel) == current.get(rel):
                continue
            try:
                old_lines = base.get(rel, b"").decode("utf-8").splitlines(keepends=True)
                new_lines = current.get(rel, b"").decode("utf-8").splitlines(keepends=True)
            except UnicodeDecodeError:
                chunks.append(f"Binary file {rel} changed\n")
                continue
            diff = difflib.unified_diff(
                old_lines,
                new_lines,
                fromfile=f"a/{rel}",
                tofile=f"b/{rel}",
            )
            chunks.append("".join(diff))
        return "\n".join(c for c in chunks if c)
