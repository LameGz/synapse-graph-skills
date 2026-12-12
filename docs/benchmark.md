# Change impact and memory over 60 commits

[English README](../README.md) · [中文首页](../README.zh-CN.md) · [Observations](../evals/long_task.jsonl) · [Scoring code](../evals/score_long_task.py)

We asked two separate questions. Which tests would fail after a particular change? Which decision is current when a developer asks about a feature by an old name? We repeated the same probes at three points in the history of one synthetic Python checkout service.

## Check the numbers

```sh
python evals/score_long_task.py
```

This offline command recomputes the tables from saved observations using Python 3.10+ and the standard library. It does not run third-party tools, rebuild the simulated repository or inject faults. The [JSON Lines file](../evals/long_task.jsonl) contains the 30 change probes and 24 first-result comparisons used below. Each row has a commit number (`step`). Empty lists mean no files and `null` means no first result.

## Which failures would we have caught?

For each checkpoint we collected predictions on the healthy code before changing it. Each probe changed one expression in one production file. We ran the entire suite after each edit and restored the file before the next change. One of the ten edits at each checkpoint was a negative control. The unmodified suite passed before and after each batch.

| Commit | Tracked files | Decisions | Test files | Failing file observations |
| ---: | ---: | ---: | ---: | ---: |
| 20 | 97 | 20 | 26 | 11 |
| 40 | 173 | 40 | 44 | 11 |
| 60 | 249 | 60 | 62 | 11 |

Across 36 full suite runs we executed 1,584 test files. Each had one assertion. An execution error would stop the experiment. A hit is a failing file selected in advance for that change. An extra is a selected file that passed that particular probe. An exact match includes every failing file and no extras, including the empty set on a negative control.

| Function-level selection | Hits | Misses | Extras | Exact matches |
| --- | ---: | ---: | ---: | ---: |
| CodeGraph | 24/33 | 9 | 0 | 21/30 |
| Synapse | 18/33 | 15 | 0 | 18/30 |
| Union | 30/33 | 3 | 0 | 27/30 |

- **Dependencies.** Changing the points calculation broke balance and checkout tests. CodeGraph followed the calls to both. Synapse had no record for them.
- **Operational knowledge.** Two tests invoked export and retry workers in subprocesses. The project had explicit checks for both. These accounted for the six hits added to CodeGraph across the three checkpoints.
- **Blind spot.** A third subprocess interaction had no decision. Both tools missed `tests/test_partner.py` three times. Full CI caught it every time.

[CodeGraph](https://github.com/colbymchenry/codegraph) `@colbymchenry/codegraph` 1.6.7 received a unique function name via `impact <function> --depth 5`. We kept distinct test files. [Synapse 63a7792](https://github.com/LameGz/synapse-graph-skills/commit/63a77927341ec0a8d551efb4336cc157e7be36a0) received the path and `module:<function>` via `impact`. We kept explicit checks and excluded filename and history hints. The union is computed during scoring. These numbers apply to function-level input only.

## Which decision came back first?

We added one decision per commit. Two decisions were replaced at commits 21 and 22 and again at 41 and 42. Only the first generation contained the original keys. Both systems received the same reviewed facts in order. We queried them in fresh processes after each 20-commit batch, checking the first result against the decision current at that checkpoint.

| Query | Synapse | Mem0 OSS |
| --- | ---: | ---: |
| File and exact symbol | 9/9 | 9/9 |
| Original key | 6/6 | 2/6 |
| Chinese paraphrase | 0/9 | 4/9 |
| Total | 15/24 | 15/24 |

At commit 60, `config:REPLAY_LIMIT` led Synapse to `rec_relay_3`. Mem0 returned the first generation. When asked in everyday Chinese how to classify a parcel at the weight threshold, Mem0 ranked the remote shipping rule first at all three checkpoints. Synapse never ranked it first.

Synapse used `recall` with a three-row limit, an 8,192-byte budget and verification text enabled. [Mem0 OSS](https://github.com/mem0ai/mem0) 2.2.1 used `infer=False`, a local [multilingual MiniLM encoder](https://huggingface.co/sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2), persistent Qdrant and the full history. We used the SDK ranking without optional lexical search, reranking or LLM extraction. The host ran Windows 11 and Python 3.12.10.

These observations depend on how the information was stored. In a follow-up at commit 60, copying the old keys and paths into the two current Mem0 entries recovered both original-key answers. Expanding predecessor scopes into a flat lookup also matched Synapse's test selections on all 30 probes. Those follow-ups are outside the saved primary scores.

## What this experiment can tell us

The same ten edits and eight questions recur at each checkpoint. One author designed both the scenarios and the queries. The experiment illustrates where documented relationships add coverage and where they leave gaps. It cannot establish a general accuracy rate, the cost of maintaining the records or an improvement over a long-context coding agent. The [cross-repository trial plan](superpowers/plans/2026-12-12-synapse-impact.md) describes how to test that separately.

## 中文解读

同一个 Python 结算项目在第 20、40、60 次提交时，各重复 10 个改动和 8 道问题。每次先固定工具建议，再逐项改代码，跑全套测试并恢复。共执行 36 轮全套测试，包含 1,584 次测试文件执行。上面的命令只用已保存的逐项数据复算表格，不会调用外部工具或重建项目。

- **选测看互补性。** 积分改动会影响余额与结账，CodeGraph 能顺着调用链找到它们。导出和重试通过子进程执行，团队登记的两项检查在三个时点共补回 6 次失败。双方都漏掉了未登记的渠道转换。保留全量 CI。
- **记忆看提问方式。** 精确文件和符号两边都命中 9/9。旧键查询 Synapse 命中 6/6，Mem0 命中 2/6。中文改写分别命中 0/9 和 4/9。补写历史别名后，Mem0 在最后一个时点也找回了两条现行规则。展开历史路径的普通清单也能复现这组图查询的选测结果。
- **适用范围。** 这次比较使用函数级输入，Mem0 关闭自动抽取。样本来自一个合成项目，反复观察相同场景。它能帮助判断哪些关系值得保存，尚不足以证明在真实大仓库里能节省多少时间。
