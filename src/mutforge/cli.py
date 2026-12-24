"""Typer + Rich CLI for running MutForge tasks, ablation benchmarks, demos, and Web UI."""

from __future__ import annotations

import tempfile
from pathlib import Path
from typing import Annotated, Any

import typer
import uvicorn
from rich.console import Console
from rich.table import Table

from mutforge.eval.harness import BenchmarkRunner, load_benchmark_tasks
from mutforge.llm.provider import MockLLMProvider, create_default_provider
from mutforge.protocol.models import (
    AgentProfile,
    LLMResponse,
    RunConfig,
    TaskMode,
    TaskSpec,
    ToolCallRequest,
)
from mutforge.runtime.engine import MutForgeEngine
from mutforge.server.app import create_app
from mutforge.storage.store import SQLiteRunStore

app = typer.Typer(
    name="mutforge",
    help="MutForge: Diff-Scoped Mutation-Guided Co-Evolutionary Software Engineering Agent.",
    no_args_is_help=True,
)
console = Console()


@app.command()
def run(
    workspace: Annotated[Path, typer.Option("--workspace", "-w", help="Path to target Python repo.")],
    title: Annotated[str, typer.Option("--title", "-t", help="Short task title.")],
    spec: Annotated[str, typer.Option("--spec", "-s", help="Task specification or path to spec .md/.txt file.")],
    mode: Annotated[TaskMode, typer.Option("--mode", help="feature | bugfix")] = TaskMode.FEATURE,
    profile: Annotated[AgentProfile, typer.Option("--profile", "-p", help="direct | dev_only | standard_dtf | mutforge")] = AgentProfile.MUTFORGE,
    model: Annotated[str, typer.Option("--model", "-m", help="Model name.")] = "deepseek-chat",
    db: Annotated[Path, typer.Option("--db", help="SQLite trace database path.")] = Path(".mutforge/runs.db"),
) -> None:
    """Run MutForge on a target workspace using a live OpenAI-compatible/DeepSeek API."""
    spec_path = Path(spec)
    description = spec_path.read_text(encoding="utf-8") if spec_path.exists() and spec_path.is_file() else spec

    provider = create_default_provider(model=model)
    store = SQLiteRunStore(db)
    engine = MutForgeEngine(provider=provider, store=store)

    task = TaskSpec(
        title=title,
        description=description,
        mode=mode,
        workspace_dir=str(workspace.resolve()),
    )
    config = RunConfig(profile=profile, model=provider.model_name)

    console.print(f"[bold cyan]MutForge[/bold cyan] starting run ({profile.value}, model={provider.model_name})...")
    summary = engine.run(task, config)

    table = Table(title=f"Run Summary: {summary.run_id}")
    table.add_column("Metric", style="bold")
    table.add_column("Value")
    table.add_row("Status", summary.status)
    table.add_row("Tests Passed", str(summary.tests_passed))
    table.add_row(
        "Mutation Score",
        f"{summary.initial_mutation_score:.1%} -> {summary.final_mutation_score:.1%}"
        if summary.initial_mutation_score is not None and summary.final_mutation_score is not None
        else "N/A",
    )
    table.add_row("Fix / Co-Evolve / Rollbacks", f"{summary.fix_rounds} / {summary.co_evolve_rounds} / {summary.rollbacks}")
    table.add_row("LLM / Tool Calls", f"{summary.total_llm_calls} / {summary.total_tool_calls}")
    table.add_row("Tokens (Cache Hits)", f"{summary.total_tokens} ({summary.cache_hit_tokens})")
    table.add_row("Est. Cost (USD)", f"${summary.estimated_cost_usd:.5f}")
    table.add_row("Duration", f"{summary.duration_ms:.0f} ms")
    table.add_row("Changed Files", ", ".join(summary.changed_files) or "(none)")
    console.print(table)
    for note in summary.review_notes:
        console.print(f"  - {note}")
    if summary.error:
        console.print(f"[bold red]Error:[/bold red] {summary.error}")
        raise typer.Exit(code=1)


@app.command(name="eval")
def evaluate(
    benchmarks_dir: Annotated[Path, typer.Option("--benchmarks", "-b", help="Benchmarks root directory.")] = Path("benchmarks"),
    profiles: Annotated[str, typer.Option("--profiles", "-p", help="Comma-separated profiles: direct,dev_only,standard_dtf,mutforge")] = "direct,dev_only,standard_dtf,mutforge",
    track: Annotated[str | None, typer.Option("--track", help="Filter track: track_a | track_b")] = None,
    tasks: Annotated[str | None, typer.Option("--tasks", help="Comma-separated task IDs to run.")] = None,
    limit: Annotated[int | None, typer.Option("--limit", "-l", help="Max number of tasks to run.")] = None,
    model: Annotated[str, typer.Option("--model", "-m", help="Model name.")] = "deepseek-chat",
    out_dir: Annotated[Path, typer.Option("--out-dir", "-o", help="Output directory for JSON, Markdown report, and charts.")] = Path("runs/eval"),
    db: Annotated[Path, typer.Option("--db", help="SQLite trace database path.")] = Path(".mutforge/runs.db"),
) -> None:
    """Run automated ablation experiments across benchmarks with hidden acceptance tests."""
    profile_list = [AgentProfile(p.strip()) for p in profiles.split(",") if p.strip()]
    task_id_list = [t.strip() for t in tasks.split(",") if t.strip()] if tasks else None

    loaded_tasks = load_benchmark_tasks(benchmarks_dir, track=track, task_ids=task_id_list)
    if limit is not None:
        loaded_tasks = loaded_tasks[:limit]
    if not loaded_tasks:
        console.print("[bold red]No benchmark tasks matched your filter.[/bold red]")
        raise typer.Exit(code=1)

    store = SQLiteRunStore(db)
    runner = BenchmarkRunner(
        provider_factory=lambda: create_default_provider(model=model),
        store=store,
    )
    console.print(
        f"[bold cyan]MutForge Eval[/bold cyan]: {len(loaded_tasks)} task(s) x "
        f"{len(profile_list)} profile(s) ({', '.join(p.value for p in profile_list)})"
    )
    result = runner.run_suite(
        tasks=loaded_tasks,
        profiles=profile_list,
        base_config=RunConfig(model=model),
        out_dir=out_dir,
        progress_cb=lambda msg: console.print(f"  [dim]{msg}[/dim]"),
    )

    table = Table(title=f"Ablation Summary ({result.model})")
    table.add_column("Profile", style="bold")
    table.add_column("Self Pass")
    table.add_column("Hidden Pass@1", style="bold green")
    table.add_column("Mutation Score")
    table.add_column("Avg Tokens")
    table.add_column("Avg Cost")
    for agg in result.aggregates:
        ms = f"{agg.avg_final_mutation_score:.1%}" if agg.avg_final_mutation_score is not None else "N/A"
        table.add_row(
            agg.profile,
            f"{agg.self_pass_rate:.1%}",
            f"{agg.hidden_pass_rate:.1%}",
            ms,
            f"{agg.avg_tokens:.0f}",
            f"${agg.avg_cost_usd:.5f}",
        )
    console.print(table)
    console.print(f"[green]Report & charts saved to:[/green] {out_dir.resolve()}")


@app.command()
def demo(
    db: Annotated[Path, typer.Option("--db", help="SQLite trace database path.")] = Path(".mutforge/runs.db"),
) -> None:
    """Run an offline zero-API-key showcase populating SQLite trace for the Web UI."""
    with tempfile.TemporaryDirectory(prefix="mutforge_demo_") as tmp:
        repo = Path(tmp) / "repo"
        repo.mkdir()
        (repo / "discount.py").write_text(
            "def is_eligible(amount: int) -> bool:\n    raise NotImplementedError\n",
            encoding="utf-8",
        )
        state = {"impl": False, "test": False, "coevolve": False}

        def handler(messages: list[dict[str, Any]], _tools: Any) -> LLMResponse:
            sys_msg = messages[0]["content"]
            if "CURRENT PHASE: PLAN" in sys_msg:
                return LLMResponse(
                    content=(
                        '{"summary": "Implement discount eligibility for amount >= 100", '
                        '"target_files": ["discount.py"], "test_files": ["test_discount.py"], '
                        '"edge_cases": ["amount == 100", "amount == 0"]}'
                    )
                )
            if "CURRENT PHASE: IMPLEMENT" in sys_msg:
                if not state["impl"]:
                    state["impl"] = True
                    return LLMResponse(
                        tool_calls=[
                            ToolCallRequest(
                                name="write_file",
                                arguments={
                                    "path": "discount.py",
                                    "content": (
                                        "def is_eligible(amount: int) -> bool:\n"
                                        "    if amount > 100:\n"
                                        "        return True\n"
                                        "    return False\n"
                                    ),
                                },
                            )
                        ]
                    )
                return LLMResponse(content="Initial implementation written.")
            if "CURRENT PHASE: TEST_GEN" in sys_msg:
                if not state["test"]:
                    state["test"] = True
                    return LLMResponse(
                        tool_calls=[
                            ToolCallRequest(
                                name="write_file",
                                arguments={
                                    "path": "test_discount.py",
                                    "content": (
                                        "from discount import is_eligible\n\n"
                                        "def test_basic():\n"
                                        "    assert is_eligible(50) is False\n"
                                        "    assert is_eligible(150) is True\n"
                                    ),
                                },
                            )
                        ]
                    )
                return LLMResponse(content="Initial unit tests written.")
            if "CURRENT PHASE: MUTATION-GUIDED CO-EVOLUTION" in sys_msg:
                if not state["coevolve"]:
                    state["coevolve"] = True
                    return LLMResponse(
                        tool_calls=[
                            ToolCallRequest(
                                name="apply_patch",
                                arguments={
                                    "path": "discount.py",
                                    "old_text": "if amount > 100:",
                                    "new_text": "if amount >= 100:",
                                },
                            ),
                            ToolCallRequest(
                                name="write_file",
                                arguments={
                                    "path": "test_discount.py",
                                    "content": (
                                        "from discount import is_eligible\n\n"
                                        "def test_basic():\n"
                                        "    assert is_eligible(50) is False\n"
                                        "    assert is_eligible(100) is True\n"
                                        "    assert is_eligible(150) is True\n"
                                    ),
                                },
                            ),
                        ]
                    )
                return LLMResponse(content="Killed boundary mutant and fixed off-by-one bug.")
            return LLMResponse(content="Done.")

        store = SQLiteRunStore(db)
        engine = MutForgeEngine(provider=MockLLMProvider(handler=handler), store=store)
        summary = engine.run(
            TaskSpec(
                task_id="offline_demo_boundary",
                title="Offline Demo: Boundary Bug Caught by Mutation Gate",
                description="Return True iff amount >= 100, else False.",
                mode=TaskMode.FEATURE,
                workspace_dir=str(repo),
                target_files=["discount.py"],
            ),
            RunConfig(profile=AgentProfile.MUTFORGE, model="mock-deepseek", mutation_score_threshold=0.95),
        )
        console.print(
            f"[bold green]Demo completed![/bold green] run_id={summary.run_id} | "
            f"Mutation Score: {summary.initial_mutation_score:.1%} -> {summary.final_mutation_score:.1%} | "
            f"Co-Evolve Rounds: {summary.co_evolve_rounds}"
        )
        console.print(f"Launch [bold cyan]uv run mutforge ui --db {db}[/bold cyan] to inspect the trace.")


@app.command()
def ui(
    host: Annotated[str, typer.Option("--host", help="Bind host.")] = "127.0.0.1",
    port: Annotated[int, typer.Option("--port", help="Bind port.")] = 8000,
    db: Annotated[Path, typer.Option("--db", help="SQLite trace database path.")] = Path(".mutforge/runs.db"),
    eval_dir: Annotated[Path, typer.Option("--eval-dir", help="Ablation eval output directory.")] = Path("runs/eval"),
) -> None:
    """Launch the MutForge FastAPI + Web Trace & Benchmark Console."""
    web_app = create_app(db_path=db, eval_dir=eval_dir)
    console.print(f"[bold cyan]MutForge Console[/bold cyan] running at http://{host}:{port}")
    uvicorn.run(web_app, host=host, port=port, log_level="info")


@app.command()
def history(
    db: Annotated[Path, typer.Option("--db", help="SQLite trace database path.")] = Path(".mutforge/runs.db"),
    limit: Annotated[int, typer.Option("--limit", "-n", help="Number of recent runs to list.")] = 20,
) -> None:
    """List recent runs recorded in the SQLite trace store."""
    if not db.exists():
        console.print(f"No trace database found at {db}.")
        return
    store = SQLiteRunStore(db)
    runs = store.list_runs(limit=limit)
    table = Table(title="MutForge Run History")
    table.add_column("Run ID")
    table.add_column("Profile")
    table.add_column("Title")
    table.add_column("Status")
    table.add_column("Mutation")
    table.add_column("Tokens")
    for r in runs:
        s = r.get("summary") or {}
        ms = (
            f"{s['initial_mutation_score']:.0%}->{s['final_mutation_score']:.0%}"
            if s.get("initial_mutation_score") is not None and s.get("final_mutation_score") is not None
            else "-"
        )
        table.add_row(
            r["run_id"],
            r["profile"],
            r["title"][:36],
            r["status"],
            ms,
            str(s.get("total_tokens", "-")),
        )
    console.print(table)


if __name__ == "__main__":
    app()
