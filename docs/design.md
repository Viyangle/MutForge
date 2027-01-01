# MutForge Architecture & Design Decisions (ADR)

## 1. Problem Statement & Core Research Insight

Most existing LLM Coding Agents follow a linear `Generate -> Test -> Fix` loop and terminate as soon as agent-authored unit tests pass (`Green = Done`).
This suffers from **Confirmation Bias ("testing one's own assumptions")**: LLM-generated tests often mirror the implementation's happy paths, achieving high line coverage while missing subtle boundary/specification bugs—or worse, weakening assertions during repair loops to make failing tests pass.

**MutForge's Core Contribution (Neuro-Symbolic Co-Evolution):**
We introduce a deterministic, zero-LLM-token **Diff-Scoped AST Mutation Gate** into an event-sourced Software Development Lifecycle (SDLC) state machine:

```text
PLAN (read-only) -> IMPLEMENT (patch + AST check + snapshot)
                 -> TEST_GEN (spec-driven, existing-test guard)
                 -> VERIFY_AND_FIX (sandboxed pytest + rollback on regression)
                 -> MUTATION_GATE (diff-scoped Python AST mutants)
                 -> CO_EVOLVE (adversarial challenge on survived mutants)
                 -> REVIEW_GATE (diff audit + integrity report)
```

Instead of mutating an entire repository (which makes classical mutation testing prohibitively slow), MutForge parses the exact changed lines from the workspace diff and applies targeted AST mutations **only to modified executable statements**. Any **Survived Mutant** becomes a falsifiable, concrete counterexample that challenges the agent against the original specification—forcing it to either strengthen its test suite or uncover a latent implementation defect.

## 2. Key Architecture Decisions (ADRs)

### ADR-001: Deterministic Finite State Machine over Free-Form Multi-Agent Chat
- **Decision:** Orchestrate SDLC phases (`PLAN`, `IMPLEMENT`, `TEST_GEN`, `VERIFY_AND_FIX`, `MUTATION_GATE`, `CO_EVOLVE`, `REVIEW_GATE`) via an explicit state machine with phase-isolated prompts and scoped tool permissions.
- **Why:** Free-form multi-agent chat (e.g., ChatDev-style role play) drifts easily, leaks noisy context across roles, and is hard to debug or evaluate reproducibly. An explicit FSM provides bounded budgets, deterministic transitions, and clean ablation switches (`dev_only`, `standard_dtf`, `mutforge_full`).

### ADR-002: Event-Sourced SQLite Persistence for Observability & Replay
- **Decision:** Persist every state transition, LLM request/response span (tokens, cache hits, latency, estimated cost), tool call, checkpoint snapshot metadata, and mutation outcome as append-only `RunEvent` records in SQLite (`storage/store.py`).
- **Why:** Enables post-hoc Web Trace inspection, deterministic failure root-cause analysis, and future Human-in-the-Loop (HITL) pause/resume without rewriting the runtime.

### ADR-003: Multi-Level Tolerant Patching + Protected Test Integrity Guard
- **Decision:** Provide an `apply_patch` tool using a 3-tier matching cascade (exact substring -> whitespace/indentation-normalized match -> line-trimmed match) followed by Python `ast.parse` syntax verification. Simultaneously enforce a `ToolPolicy` that protects pre-existing repository tests from unauthorized modification or deletion.
- **Why:** Small/medium LLMs frequently fail on strict unified-diff line numbers and occasionally delete assertions when stuck. Tolerant matching cuts edit failure rates, while protected-test policies prevent "reward hacking".

### ADR-004: Checkpoint Rollback + Negative Constraint Memory
- **Decision:** Snapshot workspace files before implementation and repair rounds. Track each verification's exact test pass/fail vector and failure signature. When a repair causes a **regression** (previously passing tests fail) or **oscillation** (identical failure signature repeats), roll back to the best checkpoint and record a concise negative constraint in working memory.
- **Why:** Prevents context pollution and error snowballing without paying the 10x-30x token cost of tree search (MCTS).

### ADR-005: Diff-Scoped AST Mutation Engine
- **Decision:** Implement an in-process Python `ast` mutator (`mutation/mutator.py`) supporting 7 core semantic operator families (comparison boundary, arithmetic, boolean logic, unary negation, constant offset, conditional branch inversion, return-value perturbation) restricted strictly to modified source lines.
- **Why:** Keeps mutation execution within seconds per run with zero LLM cost, making mutation-guided co-evolution practical inside interactive/CI agent loops.

## 3. Roadmap (v0.1 Course Deliverable -> v1.0 Industrial Platform)

- **v0.1 (Current):** Local sandbox runner, OpenAI/DeepSeek gateway + offline MockLLM, full FSM + Diff-Scoped Mutation Gate, 18-task dual-track benchmark with hidden acceptance tests, ablation harness, FastAPI + interactive Web Trace Viewer, and GitHub Actions CI.
- **v0.5 (Next):** Docker container `SandboxBackend` + Git Worktree isolation, MCP (Model Context Protocol) tool client/server support, Tree-sitter RepoMap for large codebases.
- **v1.0 (Production):** Human-in-the-Loop approval gates (`PLAN` & `REVIEW`), SWE-bench Lite / HumanEval+ public evaluation leaderboard.
