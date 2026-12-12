# Synapse Graph Memory

**改了这段代码，哪些行为可能受影响？该跑什么测试，还有哪个环境没验证？**

[English](README.md) · [使用与协议](docs/impact.md) · [智能体指南](synapse-graph-memory/SKILL.md) · [升级说明](RELEASE_NOTES.md) · [实施计划](docs/superpowers/plans/2026-12-12-synapse-impact.md)

Synapse 把团队确认过的决策、适用范围和验证要求放在 Git 里。智能体给出改动文件或符号，就能追到当前规则、测试位置和未覆盖的场景。没有规则时也能查看同名测试和可选的 Git 共同修改记录。这些线索始终与已确认的检查分开。

运行只需 Python 3.10+ 标准库。自动发现改动和读取历史时需要 Git。工具在本地按需运行，不启动守护进程，不上传代码，不执行测试。可用于任意技术栈，项目自己决定测试框架。

## 先看一次真实的项目查询

在本仓库根目录执行以下命令。

```sh
python synapse-graph-memory/scripts/synapse.py impact --paths adapters/install_adapter.py --format text
```

安装器受[宿主规则](.synapse/records/rec_paths.md)和[分发要求](.synapse/records/rec_distribution.md)约束。两条记录都要求验证解包安装，清单会合并重复项并保留两个理由。

| 推荐检查 | 原因 | 需要的环境 |
| --- | --- | --- |
| `host_paths` | 重装四种宿主，检查临时路径别名、换行和用户自有内容 | Windows、macOS、Linux |
| `unpacked` | 从解压包在含空格及非 ASCII 字符的目录安装并调用 | Windows、macOS、Linux |
| `archive` | 隔离重建并比较包内成员 | Linux |

[验证目录](.synapse/checks.json)给出具体测试位置。首次查询会列出七个缺少结果的环境项。即使提交了 Linux 的成功记录，Windows 和 macOS 仍待核对。`impact` 退出码为 0 表示成功生成计划。请读 `state` 和 `gaps`，始终保留原有完整 CI。

## 再看图关系到底做了什么

[Ledger 示例](synapse-graph-memory/examples/ledger/)固定在历史日期。下面三条命令可以直接运行。

```sh
python synapse-graph-memory/scripts/synapse.py --project synapse-graph-memory/examples/ledger impact --paths src/payment/refund.ts --symbols module:refundAmount --as-of 2026-06-15 --format text
python synapse-graph-memory/scripts/synapse.py --project synapse-graph-memory/examples/ledger impact --paths src/payment/refund.ts --symbols module:refundReceiptId --as-of 2026-06-15 --format text
python synapse-graph-memory/scripts/synapse.py --project synapse-graph-memory/examples/ledger impact --symbols config:LEGACY_REPLAY_QUOTA --as-of 2026-06-15 --format text
```

- 修改金额计算，会列出总额舍入和 UTC 结算日边界两项人工检查。
- 修改同一文件的凭证号，会报告文件和符号尚无对应规则。不能据此断定改动安全。
- 老配置键关联第一代记录。沿取代关系能找到第三代的队列交接要求。把日期改成 `2026-07-01`，终点过期，前两代保持退役。只给符号时无法绑定源码，计划保留缺口。

## 在自己的项目里用

先在 Synapse 目录中选择宿主。目标项目必须已存在。

```sh
python adapters/install_adapter.py list
python adapters/install_adapter.py codex --project "path/to/project"
```

还支持 `claude-code`、`cursor`、`gemini-cli`。也可以将 [`.skill` 文件](synapse-graph-memory.skill)作为 ZIP 解压，进入 `synapse-graph-memory` 后运行相同的安装命令。保留安装目录。宿主指令从目标仓库根目录执行，移动解释器或技能后重新安装。安装器只更新受管区块，发现冲突时停止。

| 时机 | 操作 |
| --- | --- |
| 准备改动 | `recall --paths src/pay.ts --include-verify` 查背景。`impact --paths src/pay.ts` 获取完整计划 |
| 代码改完 | 在 Git 根目录执行 `impact`。也可用 `impact --base HEAD~1 --history 50` 查看相对指定提交的改动与候选 |
| 收到结果 | 用同一组输入重复 `impact`，增加 `--results` 并提供带有计划指纹的 JSON |
| 规则变更 | 经确认后用 `remember` 写入决策，维护 `.synapse/checks.json`，运行 `check` 后一起评审 |

推荐从一条曾经漏测的规则开始。完整示例见[使用与协议](docs/impact.md)。缺少语言分析、调用链、运行覆盖率或选择器有效性证据时，继续结合项目工具判断。

## 本地验证

```sh
python scripts/build_dist.py --check
python -m unittest discover -s tests -v
python tests/test_distribution.py DistributionTests.rebuild_in_isolation
python synapse-graph-memory/scripts/synapse.py check
python evals/bench.py
python evals/impact_bench.py
```

历史召回有 8 题。新增的 15 个固定案例比较建议检查集合。字面搜索、现行清单、展开旧范围的清单和图查询分别有 7、13、15、15 题与预期完全一致。后两者在这组题上持平。仅有的两次历史查找增益来自同一条链的不同日期。样本用于防止回归，跨仓库的智能体收益仍待验证。

[MIT 许可](LICENSE) · [设计约定](docs/superpowers/specs/2026-12-12-synapse-impact-design.md)
