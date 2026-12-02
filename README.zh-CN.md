# Synapse Graph Memory

**面向 Coding Agent 的 Git 原生工程决策记忆——两条有向边、三个命令、零常驻进程。**

[![CI](https://github.com/LameGz/synapse-graph-skills/actions/workflows/test.yml/badge.svg)](https://github.com/LameGz/synapse-graph-skills/actions/workflows/test.yml)
[![Lint](https://github.com/LameGz/synapse-graph-skills/actions/workflows/lint.yml/badge.svg)](https://github.com/LameGz/synapse-graph-skills/actions/workflows/lint.yml)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue.svg)](https://www.python.org/downloads/)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)

[English](README.md) · [Skill 规范](synapse-graph-memory/SKILL.md) · [发布说明](RELEASE_NOTES.md)

Synapse 帮助编码智能体（**Claude Code**、**Codex**、**Cursor**、**Gemini CLI**）在修改代码*之前*，找回仍然有效、可追溯到原始依据的工程约束。

- **单一真源**：纯 Markdown 记录存放在 `.synapse/records/<id>.md`，随代码与 ADR 一起提交 Git 审查。
- **仅两条有向边**：`applies_to` 把隐藏约束路由到代码路径或符号；`supersedes` 将过时决定重定向到最新有效规则，且末端过期时绝不复活已废止的旧规则。
- **仅三个显式命令**：`remember`、`recall`、`check` —— 核心实现约 835 行纯 Python 3.10+ 标准库，零第三方依赖、零后台进程、零同步工具 Hook。

---

## 为什么做成这样

很多工程记忆工具之所以越做越重、最后没人维护，是因为重复造了已有基础设施早就能做得更好的轮子：

- **代码结构拓扑**（“谁调用了这个函数？”、“改这张表影响哪些接口？”）应该交给 LSP、Tree-sitter、SCIP 或代码图索引。用 Markdown 手动维护代码调用关系必然腐烂。
- **单宿主记忆**（`CLAUDE.md`、`.cursor/rules`、Auto-Memory、`~/.codex/memories`）在不同工具之间互相隔离，也缺少“新决定取代旧决定”和“过期失效”机制，时间久了规则库会自相矛盾。

Synapse 主动收缩到代码索引与静态规则之间最锋利的一块空白：

1. **零词面重叠的跨边界约束（`applies_to`）**：你在修改 `src/payment/refund.ts`，但账务日切约束写在 `docs/day-cut.md` 里、与“退款”没有任何共同词。一条 `applies_to` 边就能在改动入口直接把约束送到眼前。
2. **决策更替与防复活（`supersedes` + `valid_until`）**：通过旧配置键（`LEGACY_REPLAY_QUOTA`）搜到了 `v1`，Synapse 会沿已发布 `supersedes` 链自动追到 `v3`；一旦 `v3` 也过期，则只输出 `expired_notice`，绝不把 `v1` 或 `v2` 当成现行规则交给 Agent。

---

## 核心运行逻辑

```text
  .synapse/records/*.md  （唯一记录类型，随 Git 提交）
         │       └─ 可选 --from-doc 指针 -> docs/adr/*.md#<标题>
         ▼
  synapse.py recall --paths <文件> --query <问题或符号>
         ├─ 1. 共同词法召回（标题 + tags + 正文/ADR 段落；中英二元词 + 完整路径/符号保留）
         ├─ 2. 边 1：applies_to  （精确路径、dir/、*、**，或 config:/contract:/module: 精确符号）
         ├─ 3. 边 2：supersedes  （传递重定向至最新已发布末端；末端过期绝不复活祖先）
         └─ 4. 硬 UTF-8 字节预算（默认 450 字节、最多 3 行 JSONL；绝不截断半句规则）
         ▼
  UTF-8 JSON Lines 标准输出 -> Claude Code / Codex / Cursor / Gemini CLI
```

---

## 60 秒快速体验

克隆仓库后，直接用内置的 [Ledger 示例](synapse-graph-memory/examples/ledger/) 运行三条核心场景（只需 Python 3.10+）：

```bash
git clone https://github.com/LameGz/synapse-graph-skills.git
cd synapse-graph-skills

# 1. 跨边界召回：改 refund.ts 时，同时找回退款舍入规则与零词面重叠的账务日切约束
python synapse-graph-memory/scripts/synapse.py --project synapse-graph-memory/examples/ledger \
  recall --paths src/payment/refund.ts --as-of 2026-06-15

# 2. 三代取代链：搜 v1 旧配置键，自动沿 v1 -> v2 -> v3 重定向至现行方案 v3
python synapse-graph-memory/scripts/synapse.py --project synapse-graph-memory/examples/ledger \
  recall --query LEGACY_REPLAY_QUOTA --as-of 2026-06-15

# 3. 过期不复活：过了 v3 的 valid_until (2026-06-30) 后，仅输出 expired_notice
python synapse-graph-memory/scripts/synapse.py --project synapse-graph-memory/examples/ledger \
  recall --query LEGACY_REPLAY_QUOTA --as-of 2026-07-01

# 4. 只读图拓扑与仓库健康检查
python synapse-graph-memory/scripts/synapse.py --project synapse-graph-memory/examples/ledger \
  check --as-of 2026-06-15
```

### 上述命令的真实输出

命令 1（`--paths src/payment/refund.ts --as-of 2026-06-15`）：

```json
{"id":"rec_rounding","title":"Refund precision","matched_via":["applies_to","lexical"],"rule":"Round once after summing refund lines.","evidence":["src/payment/refund.ts"],"why":"Per-line rounding drifts from the total."}
{"id":"rec_cutoff","title":"Settlement day boundary","matched_via":["applies_to"],"rule":"Seal each batch at 23:00 UTC. Post later events to the following business day.","evidence":["docs/day-cut.md#Daily sealing"]}
```

命令 2（`--query LEGACY_REPLAY_QUOTA --as-of 2026-06-15`）：

```json
{"id":"rec_retry_v3","title":"Durable queue handoff","matched_via":["lexical"],"rule":"Enqueue failed deliveries once. A durable worker owns subsequent attempts.","evidence":["docs/retry-v2.md#Queue handoff"],"redirected_from":["rec_retry_v1"]}
```

命令 3（`--query LEGACY_REPLAY_QUOTA --as-of 2026-07-01`）：

```json
{"id":"rec_retry_v3","title":"Durable queue handoff","kind":"expired_notice","valid_until":"2026-06-30","redirected_from":["rec_retry_v1"]}
```

---

## 安装宿主规则（跨宿主共享）

四个主流宿主统一采用声明式规则接入——不安装同步工具 Hook，不后台轮询，不静默自动落盘：

```bash
python adapters/install_adapter.py list
python adapters/install_adapter.py codex --project "/path/to/your-project"
```

| 宿主 | 写入的目标项目文件 | 接入方式 |
| --- | --- | --- |
| `codex` | `AGENTS.md` | 托管 `<!-- synapse:begin/end -->` 区块 |
| `claude-code` | `CLAUDE.md` | 托管 `<!-- synapse:begin/end -->` 区块 |
| `gemini-cli` | `GEMINI.md` | 托管 `<!-- synapse:begin/end -->` 区块 |
| `cursor` | `.cursor/rules/synapse.mdc` | 托管 Cursor 规则文件 |

- **使用安装包**：解压 [synapse-graph-memory.skill](synapse-graph-memory.skill) 到任意目录，并传入 `--synapse-root "解包目录/synapse-graph-memory"`。
- **幂等与安全**：重复安装字节不变；更新只替换托管区块，保留你原有的文档段落、BOM 和换行；遇到残缺标记或已存在无标记用户规则的 Cursor 文件时直接报错并保持原件不动。

---

## 记录格式与图规则

记录存放在 `.synapse/records/<id>.md`（`id` 匹配 `rec_[a-z0-9][a-z0-9_-]*`）。既可以写独立约束卡片（正文 ≤ 30 行），也可以用 `--from-doc` 直接引用现有 ADR 标题，避免维护两份原文：

### 独立约束卡片（`rec_rounding.md`）

```markdown
---
id: rec_rounding
title: Refund precision
status: active
created: 2026-06-01
updated: 2026-06-01
evidence:
  - src/payment/refund.ts
applies_to:
  - src/payment/refund.ts
tags:
  - refundAmount
---

## Rule

Round once after summing refund lines.

## Why

Per-line rounding drifts from the total.

## Verify

Compare three fractional lines with the expected total.
```

### 薄 ADR 指针卡片（`rec_cutoff.md`，通过 `--from-doc` 生成）

```markdown
---
id: rec_cutoff
title: Settlement day boundary
status: active
created: 2026-06-01
updated: 2026-06-01
evidence:
  - "docs/day-cut.md#Daily sealing"
applies_to:
  - src/payment/refund*
source_doc: "docs/day-cut.md#Daily sealing"
---
```

后续只要修改 `docs/day-cut.md` 中 `## Daily sealing` 下的段落，下一次 `recall` 就会立刻返回最新内容。

### 图语义与一致性规则

- **落盘状态**：仅允许 `draft`、`active`、`expired`。`superseded` 永远在读取时动态推导，禁止落盘。
- **单文件原子写**：发布后继决定只写新文件的 `supersedes` 列表，全程由跨平台文件锁（`.synapse/.lock`）保护，并通过同目录临时文件 + `os.replace` 原子提交，旧文件原始字节保持不变。
- **严格拓扑保护**：自环、环、目标不存在、取代草稿、以及同一旧记录出现两个已发布后继都会被拒绝写入；`draft` 草稿后继不会遮蔽现行旧决定。
- **到期规则**：记录在 `valid_until` 当日（UTC）仍然有效，次日过期；末端过期后仅返回 `expired_notice`（不含旧 `rule`），绝不复活更早的祖先规则。

---

## CLI 命令参考

所有命令均支持 `--project <目录>`（默认 `.`）。读命令（`recall`、`check`）严格只读，空项目中不会创建 `.synapse/`、锁文件或 `__pycache__`。

### `remember` —— 显式写入或替换一条决策

```bash
# 直接引用已有 ADR 标题（推荐，无需复制原文）
python synapse-graph-memory/scripts/synapse.py --project . remember \
  --id rec_day_cut \
  --title "Settlement cutoff" \
  --from-doc "docs/day-cut.md#Daily sealing" \
  --applies-to "src/payment/refund*"

# 发布独立决策并取代旧记录
python synapse-graph-memory/scripts/synapse.py --project . remember \
  --id rec_retry_v2 \
  --title "Bounded exponential retry" \
  --rule "Cap webhook retries at 3 attempts with exponential backoff." \
  --why "Immediate retries amplify downstream incidents." \
  --verify "Trigger a 503 webhook and assert 3 attempts max." \
  --evidence "docs/retry-v2.md" \
  --supersedes rec_retry_v1

# 从标准输入读取结构化 JSON（最适合 Agent 调用）
python synapse-graph-memory/scripts/synapse.py --project . remember --json - < decision.json
```

修改措辞或补充证据可用 `--replace`（保留 `created`，仅实质变更时更新 `updated`）；如果改变了已发布决定的业务含义，应新建 ID 并声明 `--supersedes`。完整字段与重复参数见 [SKILL.md](synapse-graph-memory/SKILL.md)。

### `recall` —— 召回现行有效约束

```bash
python synapse-graph-memory/scripts/synapse.py --project . recall \
  --paths src/payment/refund.ts \
  --query "config:REFUND_RETRY_MAX" \
  --limit 3 \
  --budget-tokens 450 \
  --mode mvg \
  --as-of 2026-06-15
```

- 标准输出为 UTF-8 JSON Lines；零命中时输出 `0` 字节并退出 `0`。
- `--budget-tokens` 是保守的 **UTF-8 字节上限**（包含 JSON 标点、转义与换行，默认 `450`）。超出预算时按序降级：先去可选 `why` → 再只保留首条 `evidence` → 若完整 `rule` 加一条出处仍放不下则整条跳过，绝不截断半句业务规则。
- `--mode no-graph` 关闭两条边，仅用相同词法召回、日期过滤和预算输出，用于公平 A/B 对照。

### `check` —— 校验图与仓库健康

```bash
python synapse-graph-memory/scripts/synapse.py --project . check [--as-of YYYY-MM-DD]
```

健康返回 `0`，存在问题返回 `1` 并按 `path:line: code: reason` 输出全部诊断：格式错误、重复 ID、文件名不符、取代断边/环/分叉、失效 `source_doc` 标题、缺失本地 `evidence` 文件、超期仍标 `active` 的末端记录，以及现行末端决定中已匹配不到任何真实仓库文件的 `applies_to` 路径/glob。

---

## Synapse 明确不做什么

- **不做代码结构图 / AST 索引**：调用链与符号影响面交给 LSP、Tree-sitter、SCIP、Aider Repo Map、CodeGraph 或 GitNexus。
- **不做后台守护进程或文件监听**：零常驻进程。
- **不做逐工具同步 Hook 或从 git diff 自动落盘**：源码改了哪些文件本来就在 `git log` 里，不污染长期决策库。
- **不依赖向量库或 SQLite**：仓库级工程决策用纯 Git Markdown 即可做到毫秒级查询（示例 p95 约 10 ms），并且每条变更都能在 PR 中人工审查。

---

## 测试与五路离线消融评测

全部验证仅依赖 Python 标准库（Windows 原生终端、Ubuntu、macOS 均可直接运行，无需 Bash 或第三方包）：

```bash
python scripts/build_dist.py --check
python -m unittest discover -s tests -v
python evals/bench.py
python tests/test_distribution.py DistributionTests.rebuild_in_isolation
```

[evals/tasks.jsonl](evals/tasks.jsonl) 内置了 8 道确定性对照题，自动跑完原生搜索（优先 `rg`，缺省走标准库字面搜索）、`no-graph`、仅 `applies_to`、仅 `supersedes` 与完整 `mvg` 五路消融：

| 模式 | 隐藏约束 `Recall@3` | 有效返回 `Precision@3` | 空题误报率 | 旧规则误作现行次数 |
| --- | ---: | ---: | ---: | ---: |
| 原生字面搜索 | 0.00 | 0.50 | 25% | 2 |
| `no-graph`（纯词法） | 0.00 | 0.60 | 25% | 2 |
| 仅 `applies_to` | 0.50 | 0.67 | 25% | 2 |
| 仅 `supersedes` | 0.50 | 1.00 | 0% | 0 |
| **`mvg`（双边开启）** | **1.00** | **1.00** | **0%** | **0** |

> 以上数据仅用于验证内置 8 题 Ledger 示例的契约正确性，**不代表通用生产环境准确率**。建议把你真实仓库的历史任务填入 [evals/bench.py](evals/bench.py) 实测净收益。

修改 Skill 文件后，用单一入口重建发布包：

```bash
python scripts/build_dist.py --package
```

---

## 仓库结构

```text
synapse-graph-memory/
  SKILL.md                     # 精简 Agent 使用协议（<=120 行）
  scripts/
    model.py                   # 严格 frontmatter 解析、路径安全、ADR 标题段落读取
    store.py                   # 跨平台文件锁、原子写入、拓扑校验与 check 健康检查
    recall.py                  # 共享词法召回、applies_to、supersedes 与字节预算打包
    synapse.py                 # CLI 入口：remember | recall | check
  examples/ledger/             # 6 条记录 + ADR + 源码的确定性示例项目
synapse-graph-memory.skill     # 单一顶层目录 Skill 发布包
adapters/
  install_adapter.py           # Codex / Claude Code / Gemini CLI / Cursor 声明式安装器
  hosts/                       # 公共指令与 Cursor 规则模板
scripts/build_dist.py          # 单一打包器与只读逐字节校验器
tests/                         # 30 项模型、并发、召回、分发与行数红线测试
evals/                         # 五路离线消融评测器（bench.py + tasks.jsonl）
```

---

## 从旧版 v1.x 升级

本次大瘦身移除了三个辅助 Skill（`synapse-daily-note`、`synapse-init`、`synapse-timeline`）、全部 Bash 脚本、自动会话观察、同步 Hook、`MEMORY_MAP.*` 以及 SQLite 缓存。

工具不会自动修改你项目中原有的 `meta/*.md` 文件。详见 [发布说明](RELEASE_NOTES.md) 中的旧支付节点人工迁移示例，以及清理 `.claude/settings.json` 中五个历史 Claude Code Hook 的步骤。

---

## 开源协议

[MIT License](LICENSE) · 署名信息见 [NOTICE](NOTICE)。
