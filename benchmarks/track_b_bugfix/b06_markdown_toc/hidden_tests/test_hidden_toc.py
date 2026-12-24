from toc import extract_toc


def test_ignores_fenced_code_blocks():
    md = (
        "# Real Title\n"
        "```python\n"
        "# Not a heading\n"
        "## Also a comment\n"
        "```\n"
        "~~~bash\n"
        "# Another comment\n"
        "~~~\n"
        "## After Code\n"
    )
    entries = extract_toc(md)
    assert [(e.level, e.title, e.slug) for e in entries] == [
        (1, "Real Title", "real-title"),
        (2, "After Code", "after-code"),
    ]


def test_duplicate_headings_github_disambiguation():
    md = "# Setup\n## Setup\n### setup!\n"
    entries = extract_toc(md)
    assert [e.slug for e in entries] == ["setup", "setup-1", "setup-2"]
