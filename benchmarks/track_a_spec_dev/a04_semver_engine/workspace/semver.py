"""Semantic Version 2.0 parser, comparator, and constraint matcher."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class SemVer:
    major: int
    minor: int
    patch: int
    prerelease: tuple[int | str, ...] = ()
    build: str | None = None


def parse_semver(text: str) -> SemVer:
    raise NotImplementedError


def compare_semver(a: str | SemVer, b: str | SemVer) -> int:
    raise NotImplementedError


def satisfies(version: str | SemVer, constraint: str) -> bool:
    raise NotImplementedError
