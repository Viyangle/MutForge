"""Lightweight HTTP URL router."""

from __future__ import annotations

from trie import RouteEntry, split_path


class Router:
    def __init__(self) -> None:
        self._routes: list[RouteEntry] = []

    def add_route(self, method: str, path: str, handler: str) -> None:
        self._routes.append(RouteEntry(method=method.upper(), segments=split_path(path), handler=handler))

    def resolve(self, method: str, path: str) -> tuple[str, dict[str, str]] | None:
        req_method = method.upper()
        req_segs = split_path(path)
        for entry in self._routes:
            if entry.method != req_method or len(entry.segments) != len(req_segs):
                continue
            params: dict[str, str] = {}
            matched = True
            for rseg, qseg in zip(entry.segments, req_segs, strict=True):
                if rseg.startswith(":"):
                    params[rseg[1:]] = qseg
                elif rseg != qseg:
                    matched = False
                    break
            if matched:
                return entry.handler, params
        return None
