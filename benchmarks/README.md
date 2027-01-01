# MutForge Dual-Track Benchmark Suite

This suite evaluates end-to-end Software Engineering Agents across **18 realistic Python tasks**:

- **Track A (`track_a_spec_dev/`, 11 tasks)**: Spec-to-Code + Self-Test tasks covering classic software engineering components rich in boundary conditions.
- **Track B (`track_b_bugfix/`, 7 tasks)**: Multi-file repositories with natural-language bug reports and protected pre-existing regression tests.

- `a11_sliding_window_limiter` (Track A): Implement a rate limiter with an injected clock, exact window expiry and per-request accounting.
- `b07_url_query_builder` (Track B): Fix dropped empty values, lost duplicate keys and missing key encoding.

Each task contains:
- `task.json`: Machine-readable specification and mode (`feature` or `bugfix`).
- `workspace/`: Clean starter workspace copied into an isolated directory before each run.
- `hidden_tests/`: Authoritative acceptance tests kept **invisible** to the agent during execution and run post-hoc by the evaluation harness to measure true Pass@1.
