# MutForge Dual-Track Benchmark Suite

This suite evaluates end-to-end Software Engineering Agents across **16 realistic Python tasks**:

- **Track A (`track_a_spec_dev/`, 10 tasks)**: Spec-to-Code + Self-Test tasks covering classic software engineering components rich in boundary conditions.
- **Track B (`track_b_bugfix/`, 6 tasks)**: Multi-file repositories with natural-language bug reports and protected pre-existing regression tests.

Each task contains:
- `task.json`: Machine-readable specification and mode (`feature` or `bugfix`).
- `workspace/`: Clean starter workspace copied into an isolated directory before each run.
- `hidden_tests/`: Authoritative acceptance tests kept **invisible** to the agent during execution and run post-hoc by the evaluation harness to measure true Pass@1.
