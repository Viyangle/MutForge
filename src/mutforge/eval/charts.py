"""Publication-quality Matplotlib charts for MutForge ablation experiments."""

from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from mutforge.eval.harness import EvalSuiteResult

PROFILE_LABELS = {
    "direct": "G1: Direct\nLLM",
    "dev_only": "G2: Dev-Only\nAgent",
    "standard_dtf": "G3: Standard\nDev-Test-Fix",
    "mutforge": "G4: MutForge\n(Ours)",
}


def generate_eval_charts(result: EvalSuiteResult, out_dir: Path) -> list[Path]:
    """Generate RQ1/RQ2 grouped bar chart and RQ3 cost-vs-accuracy chart."""
    charts_dir = out_dir / "charts"
    charts_dir.mkdir(parents=True, exist_ok=True)
    generated: list[Path] = []

    if not result.aggregates:
        return generated

    # --- Chart 1: Hidden Pass@1 vs Self-Test Pass vs Mutation Score ---
    labels = [PROFILE_LABELS.get(a.profile, a.profile) for a in result.aggregates]
    x = np.arange(len(labels))
    width = 0.25

    self_pass = [a.self_pass_rate * 100.0 for a in result.aggregates]
    hidden_pass = [a.hidden_pass_rate * 100.0 for a in result.aggregates]
    mut_score = [
        (a.avg_final_mutation_score * 100.0) if a.avg_final_mutation_score is not None else 0.0
        for a in result.aggregates
    ]

    fig, ax = plt.subplots(figsize=(9.5, 5.2), dpi=160)
    b1 = ax.bar(x - width, self_pass, width, label="Self-Test Pass Rate (%)", color="#94a3b8")
    b2 = ax.bar(x, hidden_pass, width, label="Hidden Acceptance Pass@1 (%)", color="#2563eb")
    b3 = ax.bar(x + width, mut_score, width, label="Diff-Scoped Mutation Score (%)", color="#10b981")

    ax.set_ylabel("Percentage (%)", fontsize=11)
    ax.set_title(
        f"MutForge Ablation Study — Accuracy & Test Quality ({result.model})",
        fontsize=12.5,
        fontweight="bold",
        pad=12,
    )
    ax.set_xticks(x)
    ax.set_xticklabels(labels, fontsize=10)
    ax.set_ylim(0, 112)
    ax.grid(axis="y", linestyle="--", alpha=0.35)
    ax.legend(frameon=False, loc="upper left", ncol=3, fontsize=9.5)

    for bars in (b1, b2, b3):
        for bar in bars:
            h = bar.get_height()
            if h > 0:
                ax.annotate(
                    f"{h:.1f}%",
                    xy=(bar.get_x() + bar.get_width() / 2, h),
                    xytext=(0, 3),
                    textcoords="offset points",
                    ha="center",
                    va="bottom",
                    fontsize=8.5,
                )

    fig.tight_layout()
    c1 = charts_dir / "ablation_pass_and_mutation.png"
    fig.savefig(c1)
    plt.close(fig)
    generated.append(c1)

    # --- Chart 2: Token Cost vs Hidden Pass@1 (RQ3) ---
    fig, ax = plt.subplots(figsize=(8.6, 4.9), dpi=160)
    colors = ["#64748b", "#f59e0b", "#3b82f6", "#10b981"]
    offsets = {
        "direct": ((10, -24), "left"),
        "dev_only": ((10, 12), "left"),
        "standard_dtf": ((-12, -30), "right"),
        "mutforge": ((-12, 14), "right"),
    }
    xs = [a.avg_tokens / 1000.0 for a in result.aggregates]
    ys = [a.hidden_pass_rate * 100.0 for a in result.aggregates]
    for idx, agg in enumerate(result.aggregates):
        color = colors[idx % len(colors)]
        tokens_k = agg.avg_tokens / 1000.0
        acc = agg.hidden_pass_rate * 100.0
        ax.scatter([tokens_k], [acc], s=145, color=color, edgecolors="#0f172a", zorder=4)
        short = PROFILE_LABELS.get(agg.profile, agg.profile).replace("\n", " ")
        xytext, ha = offsets.get(agg.profile, ((8, 6), "left"))
        ax.annotate(
            f"{short}\n(${agg.avg_cost_usd:.4f}/task, {acc:.1f}%)",
            xy=(tokens_k, acc),
            xytext=xytext,
            textcoords="offset points",
            ha=ha,
            fontsize=8.5,
            arrowprops={"arrowstyle": "-", "color": "#94a3b8", "lw": 0.8},
        )

    max_x = max(xs) if xs else 10.0
    min_y = min(ys) if ys else 0.0
    ax.set_xlim(-max(2.0, max_x * 0.05), max_x * 1.18 + 5.0)
    ax.set_ylim(max(0.0, min_y - 18.0) if min_y >= 50.0 else -5.0, 106.0)
    ax.set_xlabel("Average Tokens per Task (Thousands)", fontsize=10.5)
    ax.set_ylabel("Hidden Acceptance Pass@1 (%)", fontsize=10.5)
    ax.set_title("RQ3: Cost-Accuracy Trade-off Across Agent Profiles", fontsize=12, fontweight="bold")
    ax.grid(True, linestyle="--", alpha=0.35)
    fig.tight_layout()
    c2 = charts_dir / "cost_vs_accuracy.png"
    fig.savefig(c2)
    plt.close(fig)
    generated.append(c2)

    return generated
