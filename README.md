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

### 4.2 18 题双轨基准消融实验（待填入全量 DeepSeek 跑分）

运行 `uv run mutforge eval --profiles direct,dev_only,standard_dtf,mutforge --model deepseek-chat --out-dir runs/eval` 后，将 `runs/eval/eval_report.md` 汇总表与对比图（复制到 `docs/images/` 下）嵌入本节。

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
