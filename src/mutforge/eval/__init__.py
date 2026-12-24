"""Automated dual-track benchmark harness, ablation runner, and chart generator."""

from mutforge.eval.charts import generate_eval_charts
from mutforge.eval.harness import (
    BenchmarkRunner,
    BenchmarkTask,
    EvalSuiteResult,
    ProfileAggregate,
    TaskEvalRecord,
    load_benchmark_tasks,
    render_markdown_report,
)

__all__ = [
    "BenchmarkRunner",
    "BenchmarkTask",
    "EvalSuiteResult",
    "ProfileAggregate",
    "TaskEvalRecord",
    "generate_eval_charts",
    "load_benchmark_tasks",
    "render_markdown_report",
]
