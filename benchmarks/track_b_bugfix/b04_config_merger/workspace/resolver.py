"""Multi-layer config resolver."""

from __future__ import annotations

from typing import Any

from merger import deep_merge


def resolve_layers(layers: list[dict[str, Any]]) -> dict[str, Any]:
    acc: dict[str, Any] = {}
    for layer in layers:
        acc = deep_merge(acc, layer)
    return acc
