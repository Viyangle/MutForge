"""Route matching helpers."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class RouteEntry:
    method: str
    segments: tuple[str, ...]
    handler: str


def split_path(path: str) -> tuple[str, ...]:
    if not path.startswith("/"):
        raise ValueError("Path must start with '/'")
    if path == "/":
        return ()
    return tuple(path[1:].split("/"))
