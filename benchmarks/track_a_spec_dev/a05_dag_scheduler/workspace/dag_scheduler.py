"""Priority-aware topological task scheduler with cycle detection."""

from __future__ import annotations


class CycleError(ValueError):
    """Raised when a cyclic dependency is detected."""


def resolve_order(
    tasks: dict[str, int],
    dependencies: dict[str, list[str]],
) -> list[str]:
    raise NotImplementedError
