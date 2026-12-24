"""Markdown ATX heading TOC extractor."""

from __future__ import annotations

import re
from dataclasses import dataclass

from slugify import slugify

HEADING_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$")


@dataclass(frozen=True)
class TocEntry:
    level: int
    title: str
    slug: str


def extract_toc(markdown: str) -> list[TocEntry]:
    entries: list[TocEntry] = []
    for line in markdown.splitlines():
        m = HEADING_RE.match(line)
        if m:
            level = len(m.group(1))
            title = m.group(2).strip()
            entries.append(TocEntry(level=level, title=title, slug=slugify(title)))
    return entries
