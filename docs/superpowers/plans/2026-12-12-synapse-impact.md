# Synapse 变更影响与验证记忆 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 为大型项目给出可解释的影响与验证清单，核对不同环境的结果，保留未知项。

**Architecture:** Git 中的 Markdown 记录是约束来源，声明式目录描述如何验证。只读规划器从变更追到现行规则，再合并验证项；实际结果作为显式输入单独核对。

**Tech Stack:** Python 3.10+ 标准库、Git、unittest、Markdown、JSON、GitHub Actions。

---

基线为 `1050219`。详见[设计约定](../specs/2026-12-12-synapse-impact-design.md)。以下核心路径均相对 `synapse-graph-memory/scripts/`。先用失败断言确认缺陷，再按依赖关系实施和回归。提交仅保存在本地。

## 目标与取舍

改动发生后，智能体应先回答受影响的行为、优先检查的场景、所需环境和未知项。保留宿主自己的会话记忆与项目的现有测试工具。长期存入 Git 的内容限于经确认的决定、来源、范围和验证方法。首版不引入图数据库、常驻索引或多语言解析器，不自动裁剪 CI。

| 入口 | 输入 | 输出与写入范围 |
| --- | --- | --- |
| `remember` | 经确认的决定、证据、适用范围、可选验证项 | 显式更新一条项目记录。新增和修改分开，既有取代关系须重申 |
| `recall` | 主题、路径、可选日期 | 保留兼容的 JSONL 摘要，按需补充验证方法 |
| `impact` | 项目文件、精确符号或 Git 差异，可选外部结果 | 返回完整决策链、验证项、候选、环境与缺口。只读 |
| `check` | 项目记录、源文档、验证目录和测试文件 | 返回带文件位置的诊断。只读 |

实际数据格式与复现命令见[使用与协议](../../impact.md)。下面五个阶段已在本地实施。后续跨仓库试验和远程发布尚未执行。

## 实施顺序与验收

### 1. 保护记录与存储边界

- [x] 在 `tests/test_integrity.py` 固定文件别名、目录重定向、规则截断、来源冲突、过期记录替换、草稿及缺失证据的回归输入。
- [x] 修改 `model.py` 和 `store.py`，按真实路径限定读写，显式区分新增与替换，未提供的状态和范围保持原值。校验规则正文不得丢弃章节，指针不能指向自身。规范化路径放到文件循环外。
- [x] 用 `python -m unittest discover -s tests -p test_integrity.py -v` 验证所有拒绝写入的测试都保留旧文件字节，再跑原先的模型、存储并发测试。

### 2. 解析变更与现行约束

- [x] 在 `tests/test_impact.py` 演示同一文件的两个符号、三代取代、缺口、无记录项目和 Git 变更。
- [x] 在 `changes.py` 支持显式路径与 Git 改动。`impact.py` 保留命中缘由，按现行终点合并，不混入词法猜测。`recall.py` 区分正文和模板词，补充 Verify。`synapse.py` 接线。
- [x] 跑 `python -m unittest discover -s tests -p test_impact.py -v`。只改凭证号时不能把金额舍入标为必验。对无证据项目要求明确提示继续完整验证。

### 3. 核对验证项与运行结果

- [x] 在 `tests/test_verification.py` 演示通过、失败、跳过、缺项、过期与重复结果。
- [x] 在 `verification.py` 定义版本化 JSON 协议。区分合法声明、可执行测试文件和外部结果，拒绝无效 ID、错误环境和错误的计划指纹。`check` 诊断悬空验证关系。
- [x] 用 `python -m unittest discover -s tests -p test_verification.py -v` 确保非通过状态始终留在缺口清单中。

### 4. 参考项目与对照评测

- [x] 扩展 `synapse-graph-memory/examples/ledger/`，在仓库根 `.synapse/` 写入实际的跨平台、分发和召回决策。区分现成测试和待补场景。
- [x] 保留 `evals/bench.py` 与 8 道历史题，在 `evals/impact_bench.py` 对照同一批决策、验证说明和测试。字面检索、现行清单、展开清单与图查询分别记录结果，不把离线命中率当作真实智能体收益。
- [x] 运行 `python evals/bench.py` 和 `python evals/impact_bench.py`。逐题核对结果，负例、过期和环境缺口必须可见。

### 5. 交付与回退

- [x] 更新 `adapters/install_adapter.py`、`adapters/hosts/instructions.md`、`scripts/build_dist.py`、`tests/test_distribution.py`，保留四宿主幂等性，纠正临时路径别名断言，验证打包后能独立规划。
- [x] 更新 `.github/workflows/`、中英文 README、`SKILL.md` 和 `RELEASE_NOTES.md`。发布必须检出指定标签并通过测试。迁移保留旧文件，回退前恢复兼容的决策记录。
- [x] 运行以下验收，安装包内容和源码应一致，完整测试和隔离重建全部通过。

```sh
python scripts/build_dist.py --package
python scripts/build_dist.py --check
python -m unittest discover -s tests -v
python tests/test_distribution.py DistributionTests.rebuild_in_isolation
python synapse-graph-memory/scripts/synapse.py check
python evals/bench.py
python evals/impact_bench.py
git diff --check
```

## 本地验收记录

本地分支为 `codex/synapse-impact-graph`。运行时与分发测试收敛到 `8180d46`。原工作区的旧版、宿主设置和发行博客未修改。以下记录以 Windows 本机为限。

| 检查 | 结果与边界 |
| --- | --- |
| 版本兼容 | Python 3.10.22、3.12.10、3.14.7 各通过 72 项测试。每个版本另做隔离重建、目录检查、两组离线评测 |
| 存储边界 | 审计脚本原 12 个输入均未复现。目录用真实 NTFS 联接，权限不允许文件符号链接时模拟重解析点标志 |
| 打包 | 24 个成员与源码逐项校验。测试覆盖四种宿主安装和重装、解包后通过宿主指令调用、非 ASCII 路径及用户文本保留 |
| 精确路径性能 | 同机 Python 3.12.10，1,000 个文件、300 条精确路径，进程内 `check` 各取 3 次中位数。基线 3,337.04 ms，复测 238.96 ms。不能外推到任意通配符或全仓库分析 |
| 远程验证 | 发布流程要求相同标签与通过测试的提交，上传前核对标签未移动。Linux、macOS 及真实发布未执行 |

### 一条可独立检查的路径

```sh
python synapse-graph-memory/scripts/synapse.py impact --paths adapters/install_adapter.py --format text
```

应出现 `rec_paths`、`rec_distribution` 两项决定和 `archive`、`host_paths`、`unpacked` 三项验证要求。没有回执时，七个环境项均为 `missing`。在[模拟跳过测试](../../../evals/impact_bench.py)中，其他环境全部通过时仍需列出 Windows 缺口。输出的成功状态不能替代真实 CI。

本机另做了一次从计划到真实回执的核对。使用 Windows Python 3.12.10 运行下列两个用例，并经真实 NTFS 目录联接重复安装四种宿主。向同一计划提交两条 Windows 通过记录后，缺口从七项减至五项，分别为 Linux 的三项和 macOS 的两项。计划仍为 `open`。

```sh
python tests/test_distribution.py -v DistributionTests.test_four_host_install_update_idempotence_and_legacy_bytes DistributionTests.test_committed_package_runs_outside_project_with_unicode_and_spaces
```

### 证据与限制

保留原有 8 道召回题。新增 15 个案例用完整检查集合计分，字面组 7 题，现行清单 13 题，展开历史路径的清单与按需图查询各 15 题。后两者都使用取代关系。普通清单遗漏的两个日期属于同一条链，不能当作独立收益。以下验收例可继续作为产品边界。

- [影响测试](../../../tests/test_impact.py)要求错误的文件与符号配对、历史宽范围、多个文件混传符号、Git 首次提交及文件变目录都能得到保守结果。
- [验证测试](../../../tests/test_verification.py)要求输入、测试文件或声明变更后拒用旧回执，缺少源文件、只有符号、测试缺失等情况保留缺口。
- [完整性测试](../../../tests/test_integrity.py)覆盖局部编辑不丢失验证说明、显式重写完整内联记录、重定向和意外覆盖保护。

## 试用计划与决策点

| 阶段 | 负责人 | 操作与退出条件 |
| --- | --- | --- |
| 兼容迁移 | 仓库维护者 | 备份未跟踪记录。升级读取器与宿主指令，运行 `check`。再引入可选字段并复核现有 ADR |
| 准备样本 | 开发和测试负责人 | 选三个技术栈不限的仓库，各六个未用于开发的改动。固定变更前提交、原任务和生产代码差异，后续新断言、修复讨论和 CI 结果只交给评分人 |
| 独立回放 | 评测负责人 | 相同模型、时间和工具预算，各组独立会话。A 为现有长上下文与原生工具，B 为 A 加上包含历史关系、全部决策与验证事实的清单，C 在 B 的相同资料上提供图查询。额外保留预展开清单对照 |
| 评分 | 模块负责人 | 各组只报优先的三个检查或场景，核对正确环境、能否真实复现回归、误报、未知项和维护耗时。父版本与新版本都运行，原有失败与不稳定项单列 |

建议只有当至少两个仓库中，C 各比 B 多找到一项经复核的重要漏测，且没有新增严重漏测时才扩大试验。若两组持平，优先降低维护成本。18 例只能用于筛选方向。整个试用阶段保留完整 CI。

## 回退

先另存试用期新决策和未跟踪资料。从同一历史点恢复版本匹配的技能包、记录、目录和宿主受管区块。重新运行该版本的健康检查和代表性查询。旧版 v1.x 的 `meta/` 与其他用户资料保留，旧钩子须逐项核对，[升级说明](../../../RELEASE_NOTES.md)列出了具体路径。
