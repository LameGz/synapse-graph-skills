# Synapse

**改了这段代码，该跑哪些测试？** Synapse 让编程智能体沿着仓库里的决策记录，找出受影响的行为、需要跑的测试，以及还缺哪些环境的结果。

[English](README.md) · [上手指南](docs/impact.md) · [智能体接入](synapse-graph-memory/SKILL.md) · [长任务实测](docs/benchmark.md) · [旧版迁移](RELEASE_NOTES.md)

[![测试](https://github.com/LameGz/synapse-graph-skills/actions/workflows/test.yml/badge.svg?branch=master)](https://github.com/LameGz/synapse-graph-skills/actions/workflows/test.yml)
[![检查](https://github.com/LameGz/synapse-graph-skills/actions/workflows/lint.yml/badge.svg?branch=master)](https://github.com/LameGz/synapse-graph-skills/actions/workflows/lint.yml)

## 试一次真实改动

你正在改安装器。Linux 打包测试过了，能确认 Windows 用户重装后，自己写的指令仍然原样保留吗？

用 Synapse 自己的仓库试一下。只需 Python 3.10+，无需安装依赖或配置模型。

```sh
git clone https://github.com/LameGz/synapse-graph-skills.git
cd synapse-graph-skills
python synapse-graph-memory/scripts/synapse.py impact --paths adapters/install_adapter.py --format text
```

```mermaid
flowchart LR
    I["install_adapter.py"] --> P["保留用户指令"]
    I --> D["保证分发包与源码一致"]
    P --> H["四种宿主重装"]
    P --> U["解压后安装"]
    D --> U
    D --> A["独立重建分发包"]
```

[宿主兼容规则](.synapse/records/rec_paths.md)和[分发规则](.synapse/records/rec_distribution.md)都要求解压验证。Synapse 保留两个理由，合并重复检查，在[清单](.synapse/checks.json)里找到测试位置和目标环境。

| 检查 | Linux | macOS | Windows |
| --- | :---: | :---: | :---: |
| `archive` · 独立重建并比对包内容 | 待验证 | — | — |
| `host_paths` · 从别名路径重装，保留原文和换行 | 待验证 | 待验证 | 待验证 |
| `unpacked` · 在含空格和非 ASCII 字符的路径安装并调用 CLI | 待验证 | 待验证 | 待验证 |

第一次没有传入任何结果，计划为 `open`，共缺 7 项。即使补上 Linux 的打包结果，Windows 重装检查仍然待验证。**Synapse 负责列计划和核对结果，测试由项目自己的工具执行。请保留全量 CI。**

## 图记忆怎么存

换一个智能体接手，它能从 Git 读到同样的规则、证据和历史。项目里只需维护两类文件。

| 文件 | 记录什么 |
| --- | --- |
| [`.synapse/records/<id>.md`](.synapse/records/) | 每条决策一个 Markdown 文件。写明规则、原因、验证方法和证据，关联文件、目录或符号。`supersedes` 指明它取代了哪条旧决策。 |
| [`.synapse/checks.json`](.synapse/checks.json) | `verified_by` 引用的检查清单，包括业务场景、必测环境和可选的测试位置。人工检查也可以入表。 |

**旧代码里的名字，如何找到今天的规则？** 试试示例项目 Ledger。用旧配置名查询，固定日期以复现当时的有效期判断。

```sh
python synapse-graph-memory/scripts/synapse.py --project synapse-graph-memory/examples/ledger impact --symbols config:LEGACY_REPLAY_QUOTA --as-of 2026-06-15 --format text
```

```text
config:LEGACY_REPLAY_QUOTA -> rec_retry_v1 -> rec_retry_v2 -> rec_retry_v3
```

沿着两次替换，能找到[队列交接规则](synapse-graph-memory/examples/ledger/docs/retry-v2.md#queue-handoff)。失败时只入队一次，后续重试交给持久化工作进程。把日期改到 `2026-07-01`，最新规则过期，系统提示复核，前两代保持退役。仅用符号可以查历史，核对测试结果还需要具体文件。

Synapse 在本地读取这些文件。只有显式执行 `remember` 才会写入决策。它不会录制对话、上传代码或启动后台服务。查询无需向量库，也无需图数据库。

## 用在自己的项目里

从仓库根目录或解压后的 [`synapse-graph-memory.skill`](synapse-graph-memory.skill) 中的 `synapse-graph-memory` 目录执行。把 `../my-project` 换成已有项目的路径。

```sh
python adapters/install_adapter.py codex --project "../my-project"
```

| 智能体 | 安装参数 | 写入位置 |
| --- | --- | --- |
| Codex | `codex` | `AGENTS.md` |
| Claude Code | `claude-code` | `CLAUDE.md` |
| Cursor | `cursor` | `.cursor/rules/synapse.mdc` |
| Gemini CLI | `gemini-cli` | `GEMINI.md` |

安装器只维护带标记的指令块。保留技能目录，移动目录或更换 Python 解释器后重新安装。在目标项目根目录运行生成的命令。

1. **从一次漏测开始。** 先登记检查，再用 `remember` 写入团队确认过的规则。按[退款舍入示例](docs/impact.md)操作，用 `check` 检查引用，把记录和清单一起提交。
2. **动手前查约束。** `recall --paths src/payment/refund.ts --include-verify` 给出精简上下文。需要完整计划时用 `impact --paths src/payment/refund.ts --symbols module:refundAmount`，区分同一文件里的不同职责。
3. **改完后看影响。** 在 Git 根目录运行 `impact --format text`，对比工作区和 HEAD，包含未忽略的新文件。`--base <ref>` 可指定比较起点。没有 Git 时可显式传路径。`--history 50` 只提供共同改动的线索。
4. **核对实际结果。** 独立执行测试，按[结果格式](synapse-graph-memory/SKILL.md#after-an-edit)填写当前 `plan_id`、检查、环境和证据。保持查询条件与日期一致，追加 `--results ../results.json`。结果文件放在工作区外。

退出码为 0 表示命令执行成功。`no_changes` 表示没有变更输入，`open` 时查看 `gaps`，`reported_pass` 表示所选检查都收到了匹配的通过报告。未登记的业务关系仍可能漏掉。

## 图记忆能多找出什么

在一个合成 Python 结算项目的第 20、40、60 次提交后，我们先按函数预测测试，再逐一注入相同的 10 个改动，跑全套测试。共观察到 33 次测试文件失败。

| 方法 | 提前选中的失败项 | 漏掉 |
| --- | ---: | ---: |
| CodeGraph 函数影响分析 | 24 / 33 | 9 |
| Synapse 明确关联的检查 | 18 / 33 | 15 |
| 两份清单取并集 | **30 / 33** | **3** |

额外找回的 6 次来自两个已登记的跨进程场景。另一个未登记的子进程调用，双方在三个时点都漏了。24 次记忆检索中，Synapse 和 Mem0 的首条结果各命中 15 次，旧键追溯和自然语言改写的表现不同。

这是同一项目上的重复观察。并集由评测脚本计算。Synapse 没有内置 CodeGraph 或 Mem0。查看[实验设置、逐条数据与复算方法](docs/benchmark.md)。

## 开发与验证

```sh
python scripts/build_dist.py --check
python -m unittest discover -s tests -v
python tests/test_distribution.py DistributionTests.rebuild_in_isolation
python synapse-graph-memory/scripts/synapse.py check
python evals/bench.py
python evals/impact_bench.py
```

修改打包内容后用 `python scripts/build_dist.py --package` 重建。前往[设计文档](docs/superpowers/specs/2026-12-12-synapse-impact-design.md)和[实施计划](docs/superpowers/plans/2026-12-12-synapse-impact.md)了解实现。

[MIT 许可证](LICENSE) · [致谢与声明](NOTICE)
