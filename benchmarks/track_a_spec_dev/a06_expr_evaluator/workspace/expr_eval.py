"""Safe arithmetic expression evaluator (no eval/exec)."""

from __future__ import annotations


def evaluate(expr: str, env: dict[str, int | float] | None = None) -> float:
    raise NotImplementedError
