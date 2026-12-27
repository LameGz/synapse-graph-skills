# 从一次变更到验证结果

## 建立第一条有用的记忆

挑一个真实漏测过的业务场景。由维护者确认触发条件、约束来源、预期结果和需要验证的环境。先把最小的例子跑通，再按回归风险扩充。下面假定你已在目标仓库根目录，技能安装在 `../synapse-graph-memory`。替换成实际路径即可。

假设 `src/payment/refund.ts` 已存在。先建 `.synapse/checks.json`，如有已有目录则在 `checks` 数组中追加条目。以下示例只需要人工核对，因此没有 `test` 字段。

```json
{
  "version": 1,
  "checks": [
    {
      "id": "rounding",
      "scenario": "三笔 0.004 的退款合计应为 0.01，只在求和后舍入一次。",
      "environments": ["ledger"]
    }
  ]
}
```

得到项目负责人确认后再写入关联。下面的操作会创建 `.synapse/records/rec_precision.md`，不会安装钩子或改动测试。

```sh
python ../synapse-graph-memory/scripts/synapse.py remember --id rec_precision --title "退款精度" --rule "先求和，最后舍入一次。" --why "逐笔舍入会引入差额。" --verify "比较三笔 0.004 的合计。" --applies-to src/payment/refund.ts --symbols module:refundAmount --verified-by rounding --evidence src/payment/refund.ts
python ../synapse-graph-memory/scripts/synapse.py check
python ../synapse-graph-memory/scripts/synapse.py impact --paths src/payment/refund.ts --symbols module:refundAmount
```

最后一条命令输出 JSON。核对 `decisions[].matches`、`rule`、`evidence` 和 `checks`。第一次会看到 `rounding` 在 `ledger` 环境缺少结果。若测试已存在，可在条目中加入 `"test": "tests/refund.test.ts::sum_then_round"`。必须先把文件路径换成项目中存在的文件。工具只检查文件，`::` 后面的选择器由项目测试框架解释。不得直接把清单拼成 shell 命令。

## 变更输入与图查询

| 输入 | 解释 |
| --- | --- |
| `impact --paths a.py b.ts` | 只看指定的仓库相对文件，允许删除的文件。路径区分大小写，允许反斜杠，禁止越出仓库 |
| `impact` | 在 Git 根目录比较工作区与 HEAD（含暂存区差异、未暂存改动与未忽略的新文件，排除 `.synapse/` 元数据；重命名保留旧、新路径；未跟踪的嵌套仓库与子模块会标为缺口）。尚无首次提交时包含索引和新文件 |
| `impact --base <ref>` | 当前工作区与指定提交直接比较，包含工作区改动。需要分叉点时先取得 merge base。不能与 `--paths` 合用 |
| `--symbols module:refundAmount` | 显式符号，区分大小写。只给符号时匹配 `applies_to` 中的独立键。与一个文件组合时，`symbols` 可收窄该文件。多个文件配一组符号时保留文件级匹配并提示 `ambiguous_symbols` |
| `--history 50` | 最多 500 个最近的第一父链非合并提交。跳过单次超过 50 个路径的改动。按测试文件共同出现次数给出弱线索，不统计因果关系 |
| `--as-of 2026-06-15` | 默认取当前 UTC 日期。该日期用于有效期判断并计入计划指纹，历史回放还须检出当时的文件版本 |
| `--format text` | 人读摘要。自动化使用默认 JSON。`recall` 默认最多三行、450 个 UTF-8 字节，`--include-verify` 可加入验证说明。超预算时可能省略整条记录 |

`applies_to` 可写精确文件、末尾带 `/` 的目录、单段内的 `*`、独占路径段的 `**`，以及 `config:`、`module:`、`contract:` 精确键。`symbols` 只能限定一个路径模式。若两个文件各有不同符号，分成两条记录，可以共用 ADR 和验证项。未提供符号时保留文件级建议。静态依赖、反射和运行覆盖率仍需项目工具分析。

`supersedes` 从新决策指向前任。查询按逆向追到已发布的终点。草稿不参与选择，终点在 `valid_until` 当天仍有效。终点过期时提示复核，祖先保持退役。新记录必须重新确认 `verified_by`，旧记录的检查不会自动沿用。每个验证项只列一次，`decisions` 保留全部理由。`candidates` 中的同名测试、被修改的测试和共同改动记录不计入已验证关系。

## 核对外部结果

用项目自己的测试工具执行，保留作业链接、日志或人工核对单。将返回的 `plan_id` 和实际证据填入以下结构。示例值只用于说明格式。为避免改变自动发现的文件集，把结果放在仓库外，也可用 `--results -` 从标准输入传入。

```json
{
  "version": 1,
  "plan_id": "<刚刚生成的计划指纹>",
  "results": [
    {
      "check": "rounding",
      "environment": "ledger",
      "status": "passed",
      "evidence": "<实际作业或核对单编号>"
    }
  ]
}
```

```sh
python ../synapse-graph-memory/scripts/synapse.py impact --paths src/payment/refund.ts --symbols module:refundAmount --results ../results.json --format text
```

- `checks.json` 和回执版本均为整数 1。验证项 ID 匹配 `[a-z][a-z0-9_-]*`，不得重复。场景是非空单行文本。环境至少一个，区分大小写，使用英文字母或数字开头，后续可含点、短横线和下划线。
- 每个验证项与环境只能报告一次。`passed` 要求非空的 `evidence`。`failed` 和 `skipped` 始终留在缺口中，省略的环境标为 `missing`。重复 JSON 键、未知字段、匹配计划中无关的检查或环境均报错。
- `plan_id` 是有效计划、命中决策的符号与源文档绑定以及输入文件、所引用的本地证据与源文档、指定测试文件内容的 SHA-256 摘要。非权威的 `candidates` 提示不参与指纹；日期、相关声明、暂存差异或文件内容变化会使回执失效。`stale_results` 时忽略旧结果，重新规划并验证。纯符号计划显示 `source_unbound`，无法确认源码，忽略回执。
- 摘要不能认证来源，也不覆盖未列出的依赖、外部环境和远程 URL 内容。`reported_pass` 仅表示清单上的项目收到了匹配的通过报告。请独立核实日志。切勿把结果写进决策或提交敏感日志。
- `open` 表示仍有未解决的问题。`unmapped_path`、`unmapped_symbol`、`unmapped_decision` 指缺少关系，`unknown_check`、`test_missing`、`evidence_missing`、`source_doc_invalid` 指关系需要修复。`expired` 要求人重新确认。`no_changes` 表示没有变更输入。
- 显式文件不存在时保留 `source_missing`，请检查拼写。Git 报告的旧文件已不在工作树中时保留 `source_deleted`，请复核删除、移动和文件改为目录的影响。两种情况都可以先预览计划，仍需人工确认。
- `impact` 成功生成计划时退出码为 0，即使有缺口也是如此。无效参数、损坏的图或无效 JSON 会返回非零。`check` 发现健康问题返回非零。始终保留完整 CI。

## 维护与回退

用 `remember --json <file>` 或 `--json -` 输入对象，字段名使用下划线。列表字段为 `applies_to`、`symbols`、`evidence`、`verified_by`、`supersedes`、`tags`。命令行逐项重复参数。已发布记录必须有证据，URL 只做格式判断，本地文件需要存在。内联正文按 `## Rule`、`## Why`、`## Verify` 排列，最多 30 行，子标题从三级开始。引用模式用 `--from-doc "docs/adr.md#标题"` 读取唯一标题下的首段正文，不得同时指定内联 Rule。

`--replace` 仅替换已有 ID，保留未指定的状态、有效期与适用范围；传入 `--valid-until ""`（或 JSON 中 `"valid_until": null`）可清除既有有效期。已发布的取代关系必须明确重申。原文档引用不变时，单改 Why 或 Verify 会保留另一段。若要切换到内联记录，须同时明确给出 Rule、Why、Verify 和证据，并省略文档指针。正式替代一条历史决定时，用新 ID 写入 `--supersedes rec_old`。校验后一起评审决策、证据、验证目录。旧版数据保留，迁移和钩子清单见[发行说明](../RELEASE_NOTES.md)。

升级先发布读取器，再添加新字段。若需恢复，保留新写的记录副本，从同一历史点还原记录、目录、程序、安装包和受管指令，重新运行对应版本的健康检查。v1.x 旧资料和用户自行维护的宿主设置均单独保留。已有工作区无需清空。

## 如何解释离线对照

运行 `python evals/impact_bench.py`。15 题来自当前仓库和 Ledger 教学项目。四组都可见同一批决策和检查。字面组使用文件名主干或符号名检索有效记录、ADR 和检查文本。清单组匹配当前有效行的路径、符号和日期。展开组预先将历史范围归到当前行。图组按改动查找并保留路径。计分比较整组检查 ID 是否完全一致，另验证图组缺口及模拟的 Windows 跳过结果。

展开组也使用了历史关系。它能检验是否需要查询时遍历图，不能回答没有这些关系的智能体能否自行推断。实验没有运行任何模型。真实项目对照和扩大试验条件见[实施计划](superpowers/plans/2026-12-12-synapse-impact.md)。
