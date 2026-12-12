# Synapse 变更影响与验证记忆 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 为大型项目给出可解释的影响与验证清单，核对不同环境的结果，保留未知项。

**Architecture:** Git 中的 Markdown 记录是约束来源，声明式目录描述如何验证。只读规划器从变更追到现行规则，再合并验证项；实际结果作为显式输入单独核对。

**Tech Stack:** Python 3.10+ 标准库、Git、unittest、Markdown、JSON、GitHub Actions。

---

基线为 `1050219`。详见[设计约定](../specs/2026-12-12-synapse-impact-design.md)。以下核心路径均相对 `synapse-graph-memory/scripts/`。每个阶段先跑新增的失败断言，再实施，重跑对应测试，单独提交。提交仅保存在本地。

### 1. 保护记录与存储边界

- [ ] 在 `tests/test_integrity.py` 固定文件别名、目录重定向、规则截断、来源冲突、过期记录替换、草稿及缺失证据的回归输入。
- [ ] 修改 `model.py` 和 `store.py`，按真实路径限定读写，显式区分新增与替换，未提供的状态和范围保持原值。校验规则正文不得丢弃章节，指针不能指向自身。规范化路径放到文件循环外。
- [ ] 用 `python -m unittest discover -s tests -p test_integrity.py -v` 验证所有拒绝写入的测试都保留旧文件字节，再跑原先的模型、存储并发测试。

### 2. 解析变更与现行约束

- [ ] 在 `tests/test_impact.py` 演示同一文件的两个符号、三代取代、缺口、无记录项目和 Git 变更。
- [ ] 在 `changes.py` 支持显式路径与 Git 改动。`impact.py` 保留命中缘由，按现行终点合并，不混入词法猜测。`recall.py` 区分正文和模板词，补充 Verify。`synapse.py` 接线。
- [ ] 跑 `python -m unittest discover -s tests -p test_impact.py -v`。只改凭证号时不能把金额舍入标为必验。对无证据项目要求明确提示继续完整验证。

### 3. 核对验证项与运行结果

- [ ] 在 `tests/test_verification.py` 演示通过、失败、跳过、缺项、过期与重复结果。
- [ ] 在 `verification.py` 定义版本化 JSON 协议。区分合法声明、可执行测试文件和外部结果，拒绝无效 ID、错误环境和错误的计划指纹。`check` 诊断悬空验证关系。
- [ ] 用 `python -m unittest discover -s tests -p test_verification.py -v` 确保非通过状态始终留在缺口清单中。

### 4. 参考项目与对照评测

- [ ] 扩展 `synapse-graph-memory/examples/ledger/`，在仓库根 `.synapse/` 写入实际的跨平台、分发和召回决策。区分现成测试和待补场景。
- [ ] 保留 `evals/bench.py` 与 8 道历史题，在 `evals/impact_bench.py` 对照同一批决策、验证说明和测试。原生、清单、图查询分别记录结果，不把离线命中率当作真实智能体收益。
- [ ] 运行 `python evals/bench.py` 和 `python evals/impact_bench.py`。逐题核对结果，负例、过期和环境缺口必须可见。

### 5. 交付与回退

- [ ] 更新 `adapters/install_adapter.py`、`adapters/hosts/instructions.md`、`scripts/build_dist.py`、`tests/test_distribution.py`，保留四宿主幂等性，纠正临时路径别名断言，验证打包后能独立规划。
- [ ] 更新 `.github/workflows/`、中英文 README、`SKILL.md` 和 `RELEASE_NOTES.md`。发布必须检出指定标签并通过测试。迁移保留旧文件，回退前恢复兼容的决策记录。
- [ ] 运行以下验收，安装包内容和源码应一致，完整测试和隔离重建全部通过。

```sh
python scripts/build_dist.py --package
python scripts/build_dist.py --check
python -m unittest discover -s tests -v
python tests/test_distribution.py DistributionTests.rebuild_in_isolation
python evals/bench.py
python evals/impact_bench.py
git diff --check
```

## 决策点

保留全量 CI，只展示候选清单。下一轮选三仓库各六个未用于开发的改动，以相同模型、资料、预算和独立会话比较。分别核对能复现真实回归的前三项、无法自动化的场景、误报、回退以及维护时间。至少两个仓库各发现一项清单组遗漏的重要场景且不引入新的严重漏测，才扩大试验。
