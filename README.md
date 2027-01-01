# MutForge: Diff-Scoped Mutation-Guided Co-Evolutionary Software Engineering Agent

[![CI](https://github.com/Viyangle/MutForge/actions/workflows/ci.yml/badge.svg)](https://github.com/Viyangle/MutForge/actions/workflows/ci.yml)

> **课程信息**：2026 大模型技术基础课程大作业（v0.1）
>
> **组员与分工**：
> | 姓名 | 学号 | 负责模块 |
> | :--- | :--- | :--- |
> | 殷晓瑞 | 241250014 | 系统架构设计、FSM 状态机运行时、Diff-Scoped AST 变异引擎、初版 16 题双轨评测基准与 Web Trace 可观测台 |
> | 朱鸣涛 | 241250048 | 双轨评测基准扩充（至 18 题）与基准校验测试 |
> | 张琼文 | 241250056 | Web Trace 控制台交互优化与 GitHub Actions CI |

---

## 1. 选题背景与核心创新

现有自主编程智能体（Coding Agent）大多采用 `Generate -> Test -> Fix` 线性闭环，在自写单元测试变绿后即停止。这一范式存在严重的 **确认偏误（Confirmation Bias / 既当运动员又当裁判）**：模型自写测试往往只验证自己预想的正常路径，导致“自写测试 100% 全绿，但隐藏边界缺陷照样漏网”。

**MutForge** 将软件工程经典的 **变异测试（Mutation Testing）** 轻量化为 **Diff-Scoped Python AST 变异门禁（零 LLM 成本）**，嵌入事件溯源驱动的端到端软件研发状态机：

```text
PLAN (Read-Only) -> IMPLEMENT (Tolerant Patch + AST Check + Snapshot)
                 -> TEST_GEN (Spec-Driven + Existing Test Guard)
                 -> VERIFY & FIX (Sandboxed pytest + Rollback on Regression/Oscillation)
                 -> MUTATION_GATE (★ Diff-Scoped AST Mutants, 0 LLM Token)
                 -> CO_EVOLVE (Adversarial Challenge on Survived Mutants)
                 -> REVIEW_GATE (Integrity Audit + Delivery Report)
```

核心亮点：
1. **Diff-Scoped AST Mutation Gate**：仅针对本次改动行注入 7 类语义变异算子（边界比较 `<↔<=`、算术、布尔逻辑、条件取反、返回值置空等），将**存活变异体**转化为确定性反例质询，迫使 Agent 对照原始 Spec 补强测试或修复隐藏源码缺陷。
2. **工业级工程护栏**：3 级容错 `apply_patch` + AST 语法预检 + 预存测试只读保护（防测试作弊）+ 回归/震荡自动 Checkpoint 回滚与负向约束记忆。
3. **全链路可观测性与评测闭环**：SQLite 事件溯源存储 + FastAPI Web Trace 回放台 + 18 题双轨评测基准（含隐藏验收测试）+ 4 组自动化消融实验（`direct` / `dev_only` / `standard_dtf` / `mutforge`）。

详细架构决策见 [docs/design.md](docs/design.md)，评测集说明见 [benchmarks/README.md](benchmarks/README.md)。

---

## 2. 环境依赖与快速体验（零 API Key 也可一键体验）

需要 Python 3.11+ 与 `uv`。

```bash
# 1. 安装依赖
uv sync

# 2. 运行全量离线单测与集成测试（无需 API Key）
uv run pytest -v

# 3. 静态代码检查
uv run ruff check src tests

# 4. 运行离线 Co-Evolution 演示，并打开 Web Trace 控制台查看轨迹与变异演化
uv run mutforge demo
uv run mutforge ui
# 浏览器打开 http://127.0.0.1:8000
```

---

## 3. 使用 DeepSeek API 运行真实任务与消融评测

复制 `.env.example` 为 `.env` 并填入 `DEEPSEEK_API_KEY`：

```bash
# 单任务运行
uv run mutforge run \
  --workspace ./path/to/repo \
  --title "Implement TTL LRU Cache" \
  --spec ./spec.md \
  --profile mutforge \
  --model deepseek-chat

# 运行双轨基准消融实验（自动输出 eval_results.json、eval_report.md 与 Matplotlib 对比图）
uv run mutforge eval \
  --profiles direct,dev_only,standard_dtf,mutforge \
  --model deepseek-chat \
  --out-dir runs/eval

# 可快速先跑前 4 题做冒烟验证：
uv run mutforge eval --limit 4 --model deepseek-chat --out-dir runs/eval_smoke
```

---

## 4. 实验结果与界面展示

### 4.1 Web Trace 与变异演化观测台

运行 `uv run mutforge demo && uv run mutforge ui` 后，可在浏览器中按关键词 / Profile / 状态筛选历史轨迹，查看每个阶段的耗时与 Token 消耗、Diff-Scoped 变异得分进度条以及事件级 JSON Trace：

![MutForge Web Trace Console](docs/images/web_console.png)

### 4.2 18 题双轨基准全量消融实验（`deepseek-chat`）

我们在全部 **18 道双轨评测题**（Track A 11 题 + Track B 7 题，共 18 × 4 = 72 次独立沙箱运行，零 API 报错）上对比了 4 个消融配置：

#### 总体对比（RQ1 / RQ2 / RQ3）

| Profile | 题数 | 自测通过率 | 隐藏验收 Pass@1 (RQ1) | Track A (11 题) | Track B (7 题) | 变异得分 Init → Final (RQ2) | 平均 Token | 单题成本 (USD) | 平均耗时 | Co-Evolve 轮数 | 回滚次数 |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `direct` (单轮基线) | 18 | 38.9% | **88.9%** (16/18) | 81.8% (9/11) | 100.0% (7/7) | N/A | 7,287 | \$0.00191 | 6.2s | 0.00 | 0 |
| `dev_only` (规划+实现) | 18 | 38.9% | **94.4%** (17/18) | 90.9% (10/11) | 100.0% (7/7) | N/A | 25,047 | \$0.00557 | 14.5s | 0.00 | 0 |
| `standard_dtf` (传统闭环) | 18 | 77.8% | **94.4%** (17/18) | 90.9% (10/11) | 100.0% (7/7) | 97.3% → 97.3% | 100,664 | \$0.02015 | 37.6s | 0.00 | 16 |
| `mutforge` (完整方案) | 18 | **100.0%** | **94.4%** (17/18) | **100.0%** (11/11) | 85.7% (6/7) | **95.4% → 96.8%** | 103,868 | **\$0.01854** | 71.3s | **0.56** | **7** |

> 注：`standard_dtf` 的变异得分仅统计自测通过的 14/18 题（另 4 题自测失败未进入门禁）；`mutforge` 在全部 18/18 题均通过自测并完成 Diff-Scoped 变异门禁。

![MutForge Ablation Accuracy and Mutation Score](docs/images/ablation_pass_and_mutation.png)

![MutForge Cost vs Accuracy Trade-off](docs/images/cost_vs_accuracy.png)

#### 核心实验结论

1. **RQ1（端到端正确性与自测收敛）**：在更复杂的从零实现任务 **Track A（11 题）** 上，`mutforge` 达到 **11/11（100.0%）** 隐藏验收通过率，显著高于 `direct`（81.8%）以及 `dev_only` / `standard_dtf`（均为 90.9%）；在全量 18 题上，`mutforge` 自测收敛率达 **100.0%**（18/18），而 `standard_dtf` 仅有 77.8%（14/18，回滚 16 次）。
2. **RQ2（Diff-Scoped 变异门禁与协同演化）**：`mutforge` 在 18 题上平均触发 **0.56 轮** Co-Evolution，将平均变异得分从 **95.4% 提升至 96.8%**（其中 Track B 从 **96.2% → 98.9%**）。典型案例：
   - **`b06_markdown_toc`（81.2% → 100.0%）**：初版自测全绿但变异门禁暴露 3 个存活变异体（`toc.py:31` 反引号 info-string 边界判断 `COMP_BOUNDARY` 及 `toc.py:40,43` 返回值置空 `RETURN_NONE`）；经过 1 轮 Co-Evolution 补强 `tests/test_toc_fences.py` 后，全部存活变异体被击杀（`survived: 3 → 0`）。
   - **`a10_cron_matcher`（87.5% → 93.8%）**：存活边界变异体（`step <= 0 → step < 0`、`start > end → start >= end`）暴露步长与区间反转测试盲区，Co-Evolution 补齐边界断言，最终隐藏验收全过（`direct` 该题失败）。
3. **RQ3（成本收益与方法边界分析）**：得益于零 LLM Token 的本地 AST 变异门禁与高 Prompt Cache 命中率，`mutforge` 平均单题成本仅 **\$0.0185**（反而略低于频繁回滚重试的 `standard_dtf` 的 \$0.0202），全量 72 次评测总费用仅约 **\$0.83**。同时我们在 `b04_config_merger` 上也观察到经典变异测试的理论边界——该题 `mutforge` 在已实现代码行上达到 100% 变异得分，但隐藏测试 2/3 未过（属于**遗漏型缺陷 / Omission Fault**，即未实现的分支无法被源码变异覆盖），这也印证了变异门禁应与 Spec 契约测试互补。

<details>
<summary>展开查看 18 题逐题隐藏验收矩阵（括号内为最终 Diff-Scoped 变异得分）</summary>

| Task ID | Track | `direct` | `dev_only` | `standard_dtf` | `mutforge` |
| :--- | :---: | :---: | :---: | :---: | :---: |
| `a01_ttl_lru_cache` | track_a | PASS | PASS | PASS (100%) | PASS (100%) |
| `a02_token_bucket` | track_a | PASS | PASS | PASS (94%) | PASS (88%) |
| `a03_interval_scheduler` | track_a | FAIL | FAIL | PASS | PASS (100%) |
| `a04_semver_engine` | track_a | PASS | PASS | PASS | PASS (75%) |
| `a05_dag_scheduler` | track_a | PASS | PASS | PASS (88%) | PASS (94%) |
| `a06_expr_evaluator` | track_a | PASS | PASS | PASS (100%) | PASS (100%) |
| `a07_mini_wal_kv` | track_a | PASS | PASS | PASS (100%) | PASS (100%) |
| `a08_circuit_breaker` | track_a | PASS | PASS | PASS (94%) | PASS (100%) |
| `a09_query_filter` | track_a | PASS | PASS | FAIL | PASS (100%) |
| `a10_cron_matcher` | track_a | FAIL | PASS | PASS | PASS (94%) |
| `a11_sliding_window_limiter` | track_a | PASS | PASS | PASS (100%) | PASS (100%) |
| `b01_cart_coupon_stacking` | track_b | PASS | PASS | PASS (100%) | PASS (100%) |
| `b02_quota_ledger` | track_b | PASS | PASS | PASS (100%) | PASS (100%) |
| `b03_path_router` | track_b | PASS | PASS | PASS (100%) | PASS (92%) |
| `b04_config_merger` | track_b | PASS | PASS | PASS (100%) | FAIL (100%) |
| `b05_retry_queue` | track_b | PASS | PASS | PASS (100%) | PASS (100%) |
| `b06_markdown_toc` | track_b | PASS | PASS | PASS (88%) | PASS (100%) |
| `b07_url_query_builder` | track_b | PASS | PASS | PASS (100%) | PASS (100%) |

</details>

---

## 5. 参考资料、模型与许可证

### 参考文献
- Yao et al., *ReAct: Synergizing Reasoning and Acting in Language Models*, ICLR 2023. [https://arxiv.org/abs/2210.03629](https://arxiv.org/abs/2210.03629)
- Jimenez et al., *SWE-bench: Can Language Models Resolve Real-World GitHub Issues?*, ICLR 2024. [https://arxiv.org/abs/2310.06770](https://arxiv.org/abs/2310.06770)
- Jia & Harman, *An Analysis and Survey of the Development of Mutation Testing*, IEEE TSE 2011. [https://doi.org/10.1109/TSE.2010.62](https://doi.org/10.1109/TSE.2010.62)

### 模型与开源依赖说明
- **评测模型 API**：DeepSeek API (`deepseek-chat`，OpenAI 兼容接口，遵循 DeepSeek 使用条款)。
- **核心开源库**：FastAPI (MIT)、Pydantic (MIT)、Typer (MIT)、Rich (MIT)、httpx (BSD-3-Clause)、Matplotlib (PSF-based)、pytest (MIT)、Ruff (MIT)。
- **本项目许可证**：[MIT License](LICENSE)
