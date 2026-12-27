<p align="center">
  <img src="docs/assets/banner.png" alt="Synapse 图记忆。根据代码改动和项目决策列出要跑的测试，指出还缺哪些环境的结果。" width="100%">
</p>

<p align="center">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-0F766E?style=flat-square" alt="MIT License"></a>
  <img src="https://img.shields.io/badge/Python-3.10%2B-2563EB?style=flat-square" alt="Python 3.10+">
  <a href="adapters/install_adapter.py"><img src="https://img.shields.io/badge/agents-4-0F172A?style=flat-square" alt="4 coding agents"></a>
  <a href="tests/"><img src="https://img.shields.io/badge/tests-102%20cases-0F766E?style=flat-square" alt="102 test cases"></a>
  <a href="https://github.com/LameGz/synapse-graph-skills/actions/workflows/test.yml"><img src="https://github.com/LameGz/synapse-graph-skills/actions/workflows/test.yml/badge.svg?branch=master" alt="CI"></a>
</p>

<p align="center">
  <b>Synapse 让编程智能体记住，项目里哪些地方改了就得一起测。</b><br>
  改一个文件、一个函数，或者直接看 Git 里的改动，就能查到当初为什么定这条规矩、该跑哪些测试。<br>
  跑完再把结果交给它核对。哪怕只跳过了 Windows 上的一项检查，它也会单独列出来。
</p>

<p align="center">
  <a href="#为什么做它">为什么做它</a> ·
  <a href="#它是怎么工作的">工作方式</a> ·
  <a href="#实测效果">实测效果</a> ·
  <a href="#图记忆存在哪里">本地存储</a> ·
  <a href="#跑起来">跑起来</a> ·
  <a href="#文档">文档</a> ·
  <a href="README.en.md">English</a>
</p>

<br>

## 为什么做它

智能体能读的代码越来越多，可项目做久了，有些重要的事很难从代码里看出来。

- **改了导出函数，谁会想到跑清分测试？** 清分程序通过子进程调用导出脚本。两边没有直接的 `import`，翻调用关系很容易漏掉。
- **半年前定的重试规则，今天还算数吗？** 配置改过两次名字，旧工单里却只写了第一代。搜到原文，还得查后来谁接手了重试。
- **CI 里一眼望去全是绿的，Windows 重装测了吗？** Linux 打包成功，只能回答包能不能构建。用户自己写的规则在重装后会不会丢，得在对应系统上再验一次。

我们把这些经验做成了 **Synapse 的图记忆**。每当团队确认一条容易漏掉的约定，就把它适用的代码、判断依据和回归测试连起来，跟代码一起提交。下次换人、换会话、换智能体，都能从这次改动找到那条约定。

## 先把边界说清楚

- **需要有人确认规则。** Synapse 不会自动抄录聊天，也不会从空仓库里推断出所有业务依赖。同名测试和 Git 共同改动历史只作提示。
- **保留全量 CI。** Synapse 列检查、核对报告。测试仍由你或 CI 执行。没有匹配到规则时，工具会标出未知项。
- **本地即可运行。** 核心只用 Python 3.10+ 标准库。显式给路径时连 Git 都不需要。无需模型密钥、数据库或后台服务。

## 它是怎么工作的

拿这个仓库自己的安装脚本 [`install_adapter.py`](adapters/install_adapter.py) 试一次。第一次运行只读已有文件，不会安装任何东西。

```sh
git clone https://github.com/LameGz/synapse-graph-skills.git
cd synapse-graph-skills
python synapse-graph-memory/scripts/synapse.py impact --paths adapters/install_adapter.py --format text
```

<p align="center">
  <img src="docs/assets/architecture.png" alt="安装器命中两条决策。两条都要求解压安装，去重后有三项检查、七个环境结果。模拟跳过 Windows 重装后计划仍为 open。" width="100%">
</p>

1. **先看改动碰了哪两条规矩。** [宿主兼容规则](.synapse/records/rec_paths.md)要求保留用户手写的指令和换行符。[分发规则](.synapse/records/rec_distribution.md)要求发布包与经过测试的源码一致。
2. **把重复的检查合在一起。** 两条规则都要求解压后安装。`unpacked` 只列一次，两个理由都保留。加上四种宿主重装和独立重建，一共三项检查。
3. **按环境逐项对账。** [检查清单](.synapse/checks.json)要求前两项各验三个系统，重建只验 Linux，共七项。上面的命令没有传结果，所以七项都待验证。图中又**模拟**了六项通过、Windows 重装跳过，计划依然是 `open`。

<details>
<summary>怎样把真实测试结果交给 Synapse？</summary>

去掉 `--format text` 可以拿到 JSON 格式的计划。运行测试后，按[结果样例](synapse-graph-memory/SKILL.md#after-an-edit)填写本次 `plan_id`、检查名、环境、状态和通过证据。把报告放在工作区外，用相同的查询条件和评估日期再核对一次。

```sh
python synapse-graph-memory/scripts/synapse.py impact --paths adapters/install_adapter.py --results ../results.json
```

退出码为零只说明命令执行成功。`no_changes` 表示没有变更输入。`open` 时查看 `gaps`。`reported_pass` 表示所选检查都收到了匹配的通过报告。要复现图里的模拟跳过，运行 `python evals/impact_bench.py`。

</details>

## 实测效果

### 同一个文件，改两个函数，建议一样吗？

仓库自带一个[结算项目](synapse-graph-memory/examples/ledger/)。两个函数都在 `src/payment/refund.ts`。把函数名一起交给 Synapse，结果就不同了。

| 改动位置 | 查到了什么 | 下一步 |
| --- | --- | --- |
| `refundAmount` · 退款金额 | `rounding` 和 `day_cut` | 核对三笔 0.004 求和后舍入为 0.01，再检查 UTC 23:00 前后的入账日 |
| `refundReceiptId` · 凭证编号 | `unmapped_path` 和 `unmapped_symbol` | 现有规则没有覆盖这个函数，需要另查凭证相关测试 |

<details>
<summary>运行两条命令，查看完整输出</summary>

```sh
python synapse-graph-memory/scripts/synapse.py --project synapse-graph-memory/examples/ledger impact --paths src/payment/refund.ts --symbols module:refundAmount --as-of 2026-06-15 --format text
python synapse-graph-memory/scripts/synapse.py --project synapse-graph-memory/examples/ledger impact --paths src/payment/refund.ts --symbols module:refundReceiptId --as-of 2026-06-15 --format text
```

</details>

### 模拟维护 60 次提交，图记忆多找回了什么？

我们在同一个 Python 结算项目的第 20、40、60 次提交后，重复做同一组 10 个改动。每次先让工具选测试，再改代码、跑全套测试、恢复现场。36 轮全量执行中，共观察到 33 次测试文件失败。

<p align="center">
  <img src="docs/assets/benchmark.png" alt="函数级选测命中 33 次失败中的 24 次、18 次和 30 次，分别对应 CodeGraph、Synapse 和并集。检索首条命中 Synapse 与 Mem0 均为 15/24。" width="100%">
</p>

- **看选测。** CodeGraph 顺着调用链找到了积分改动影响的余额和结账测试。Synapse 靠两条已登记的跨进程规则，补回导出和重试的 6 次失败。另一个没有登记的子进程调用，双方在三个时点都漏了。
- **看记忆。** 用原来的配置名或契约键找现行决定，Synapse 首条命中 6/6，Mem0 命中 2/6。换成中文口语提问，分别是 0/9 和 4/9。事后把旧名补到 Mem0 的新记录里，最后一个时点的两道旧键题也都找回来了。

这次只测了一个合成项目，Mem0 关闭自动抽取。**30/33 是评测脚本合并两份清单的结果**。Synapse 单独命中 18/33，未内置 CodeGraph 或 Mem0。用 `python evals/score_long_task.py` 可以复算[逐条数据](evals/long_task.jsonl)，[实验说明](docs/benchmark.md#中文解读)列出了条件和局限。

## 图记忆存在哪里

打开项目根目录就能看到。每条决策一份 Markdown，检查清单一份 JSON，评审时和代码一起看差异。

```text
.synapse/
├── records/
│   ├── rec_paths.md          # 哪些改动要保留用户指令
│   ├── rec_distribution.md   # 怎样验证安装包与源码一致
│   └── rec_recall.md         # 旧规则何时退出使用
└── checks.json               # 检查名称、场景、必测环境和测试位置
```

`applies_to` 指向文件、目录或业务键，`symbols` 可以收窄到具体函数。`verified_by` 连到检查清单。规则换代时，在新记录里用 `supersedes` 指向前任。

**只有旧配置名，还能找到今天的规则吗？** 用示例项目的历史日期试一下。

```sh
python synapse-graph-memory/scripts/synapse.py --project synapse-graph-memory/examples/ledger impact --symbols config:LEGACY_REPLAY_QUOTA --as-of 2026-06-15 --format text
```

```text
config:LEGACY_REPLAY_QUOTA -> rec_retry_v1 -> rec_retry_v2 -> rec_retry_v3
```

沿着两次替换，能找到[第三代规则](synapse-graph-memory/examples/ledger/docs/retry-v2.md#queue-handoff)。失败时只入队一次，后续重试交给持久化工作进程。把日期改到 `2026-07-01`，第三代已经过期，系统提示复核，前两代继续退役。只用符号能查历史，核对测试结果还需要传入文件路径。

## 跑起来

从仓库根目录执行下面的命令。也可以[下载技能包](synapse-graph-memory.skill)，按 ZIP 解压，进入其中的 `synapse-graph-memory` 目录再执行。把 `../my-project` 换成已有项目的路径。

```sh
python adapters/install_adapter.py codex --project "../my-project"
```

| 编程智能体 | 安装参数 | 写入位置 |
| --- | --- | --- |
| Codex | `codex` | `AGENTS.md` |
| Claude Code | `claude-code` | `CLAUDE.md` |
| Cursor | `cursor` | `.cursor/rules/synapse.mdc` |
| Gemini CLI | `gemini-cli` | `GEMINI.md` |

安装器只维护带标记的指令块。保留技能目录，移动目录或更换 Python 解释器后重新安装。接下来在目标项目根目录使用生成的命令。

1. 从上次漏掉的一条回归测试开始，照[退款舍入示例](docs/impact.md)登记检查，用 `remember` 写入确认过的规则。运行 `check` 校验后一起提交。
2. 改动前用 `recall --paths src/payment/refund.ts --include-verify --budget-tokens 1800` 快速查约定，需要完整清单时用 `impact`。在 Git 根目录不传路径时，默认比较工作区与 HEAD，包含未忽略的新文件。
3. 改动后把测试结果交给 `impact --results ../results.json` 核对。想指定比较起点用 `--base <ref>`，想看最近共同改动过的测试用 `--history 50`。

<details>
<summary>维护者命令 · 全量验证、打包和重绘配图</summary>

```sh
python scripts/build_dist.py --check
python -m unittest discover -s tests -v
python tests/test_distribution.py DistributionTests.rebuild_in_isolation
python synapse-graph-memory/scripts/synapse.py check
python evals/bench.py
python evals/impact_bench.py
python evals/score_long_task.py
```

修改打包内容后用 `python scripts/build_dist.py --package` 重建。中文首页 `README.md` 与旧链接 `README.zh-CN.md` 保持一致。

配图用 [HTML 排字和 SVG 连线](scripts/readme.html)，由[绘图脚本](scripts/render_readme.py)读取实际计划和已保存的实验数据。在装有 Edge、中文字体和 uv 的环境中执行以下命令可重绘六张 PNG。只有绘图需要 Playwright。

```sh
uv run --with playwright==1.55.0 python scripts/render_readme.py --channel msedge
```

</details>

## 文档

| 文档 | 适合什么时候看 |
| --- | --- |
| [智能体操作指南](synapse-graph-memory/SKILL.md) | 接入编程智能体，查命令和结果格式 |
| [从一次变更到验证结果](docs/impact.md) | 写第一条记录，处理范围、过期和验证缺口 |
| [长任务实验](docs/benchmark.md) · [复算脚本](evals/score_long_task.py) | 核对 CodeGraph、Synapse 和 Mem0 的对照条件 |
| [设计文档](docs/superpowers/specs/2026-12-12-synapse-impact-design.md) · [实施计划](docs/superpowers/plans/2026-12-12-synapse-impact.md) | 了解实现与跨仓库试验计划 |
| [旧版迁移](RELEASE_NOTES.md) | 升级旧记录、清理旧钩子或回退 |

## 致谢

首页布局和[图文排版方法](https://github.com/LameGz/MemoPPT/blob/main/docs/hybrid-diagram-recipes.md)借鉴了 [MemoPPT](https://github.com/LameGz/MemoPPT)。感谢 [CodeGraph](https://github.com/colbymchenry/codegraph) 和 [Mem0](https://github.com/mem0ai/mem0) 提供可在本地复核的开源工具。

[MIT 许可证](LICENSE) · [项目声明](NOTICE)
