# Synapse Graph Memory

[English](README.md)

Synapse 帮助编码智能体在修改代码前找回仓库决策。运行时只需 Python 3.10+
标准库。决策保存在 `.synapse/records/<id>.md`，可随项目提交。

## 试用 Ledger 示例

在本仓库中运行以下命令。示例使用固定的验收日期。

```text
python synapse-graph-memory/scripts/synapse.py --project synapse-graph-memory/examples/ledger recall --paths src/payment/refund.ts --as-of 2026-06-15
python synapse-graph-memory/scripts/synapse.py --project synapse-graph-memory/examples/ledger recall --query LEGACY_REPLAY_QUOTA --as-of 2026-07-01
python synapse-graph-memory/scripts/synapse.py --project synapse-graph-memory/examples/ledger check --as-of 2026-06-15
```

第一条找回退款舍入规则和跨模块的日切约束。第二条沿三代重试决策找到过期
末端，只返回 `expired_notice`。

## 安装宿主规则

```text
python adapters/install_adapter.py list
python adapters/install_adapter.py codex --project "路径 包含空格"
```

| 宿主 | 规则文件 |
| --- | --- |
| `codex` | `AGENTS.md` |
| `claude-code` | `CLAUDE.md` |
| `gemini-cli` | `GEMINI.md` |
| `cursor` | `.cursor/rules/synapse.mdc` |

可解压 [Skill 安装包](synapse-graph-memory.skill)，再用
`--synapse-root "解包目录/synapse-graph-memory"` 指向技能目录。安装器只维护
宿主文件中带标记的区域。如果已有未标记且包含用户内容的 Cursor 规则，需要先
移动或重命名该文件。只有显式调用 `remember` 才会写入决策。

## 写入、召回与检查

```text
python synapse-graph-memory/scripts/synapse.py --project "路径 包含空格" remember --id rec_day_cut --title "Settlement cutoff" --from-doc "docs/day-cut.md#Daily sealing" --applies-to "src/payment/refund*"
python synapse-graph-memory/scripts/synapse.py --project "路径 包含空格" recall --paths "src/payment/refund.ts"
```

`--from-doc` 使用 ADR 唯一标题下的首个段落，并自动把引用加入证据。
可通过 `--rule`、`--why`、`--verify` 和 `--evidence` 写独立记录，
也可用 `--json -` 或 `--json <file>` 读取 UTF-8 JSON 对象。[Skill 文档](synapse-graph-memory/SKILL.md)
列出了字段及重复参数。

发布后继仅写入新记录的 `supersedes`，旧文件保留原始字节。
`--replace` 编辑同 ID 的记录并保留 `created`，实质变更时才更新 `updated`。
`valid_until` 当日仍然有效。末端过期后，祖先记录继续处于被取代状态。

`recall` 和 `check` 均为只读，支持 `--as-of YYYY-MM-DD`，默认 UTC 当日。
召回输出 UTF-8 JSON Lines，空结果输出 0 字节。默认最多三条。
`--budget-tokens` 的默认值为 450，按最终 UTF-8 **字节**计费，包含
JSON 标点、转义和换行。`--mode no-graph` 可用共同词法召回做对照。

`check` 报告格式问题、图断边及冲突、失效 ADR、缺失证据、现行决定失效的适用
路径，以及过期但仍标为 `active` 的末端决定。

## 升级旧项目与验收

这次升级移除了三个辅助 Skill、自动记录、Hook 安装以及旧 MAP 和 SQLite
运行时。[发布说明](RELEASE_NOTES.md)包含旧支付节点的手工迁移示例和 Claude
Code 五个残留 Hook 的清理步骤。

```text
python scripts/build_dist.py --check
python -m unittest discover -s tests -v
python evals/bench.py
python tests/test_distribution.py DistributionTests.rebuild_in_isolation
```

离线评测覆盖原生搜索、纯词法召回、单用适用边、单用取代边及双边模式。原生
搜索只读取示例源码与 ADR，优先使用 `rg`，缺失时使用标准库字面搜索。
评测报告区分原生搜索输出大小与图召回 JSON Lines 大小。

使用 `python scripts/build_dist.py --package` 重建 Skill 安装包。
