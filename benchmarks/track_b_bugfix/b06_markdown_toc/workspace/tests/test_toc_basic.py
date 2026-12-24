from toc import TocEntry, extract_toc


def test_basic_headings():
    md = "# Intro\n\nSome text.\n\n## Getting Started\n"
    assert extract_toc(md) == [
        TocEntry(level=1, title="Intro", slug="intro"),
        TocEntry(level=2, title="Getting Started", slug="getting-started"),
    ]
