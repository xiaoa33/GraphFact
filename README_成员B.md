# SciFact 科学命题核验 · 成员 B（已对接成员 A GraphFact）

给定英文科学命题，基于成员 A 交付的 [`GraphFact`](https://github.com/xiaoa33/GraphFact) 细粒度生物医学知识图谱（5,183 篇论文、45,952 句原文、48,275 条发现、58,455 个归一实体）或本地独立摘要库，完成命题解析、多维度匹配与图文协同事实核验，输出 `SUPPORT`、`CONTRADICT` 或 `NOINFO` 及通过结构校验的可追溯引文。面向课程实验，不能用于临床判断。

## 对接成员 A（GraphFact）正式图谱

详细接入说明、约束清单和成员 C 评测格式见 [GraphFact 对接说明](docs/GraphFact对接说明.md)。

1. **直接连接成员 A 的 GraphFact 仓库**（需先在 GraphFact 目录执行 `git lfs pull` 和 `python retrieve_evidence.py --prepare --rebuild-access`）：

```sh
.venv/bin/python -m kgverify verify --graphfact /path/to/GraphFact --semantic --answer-only \
  "Converting apoE4 to apoE3 by gene editing prevents the pathology associated with apoE4 in human iPSCderived neurons."
.venv/bin/python -m kgverify batch --graphfact /path/to/GraphFact --semantic --resume claims_dev.jsonl outputs/dev.jsonl
.venv/bin/python -m kgverify serve --graphfact /path/to/GraphFact --semantic --port 8765
```

2. **直接核验成员 A 已导出的上下文 JSON**（无需下载 913 MiB LFS 大文件，本仓库已内置成员 A 的 ApoE4 示例上下文 `examples/graphfact_context.json`）：

```sh
.venv/bin/python -m kgverify verify-context --semantic --answer-only examples/graphfact_context.json
.venv/bin/python -m kgverify batch-context --semantic /path/to/GraphFact/build_graph/validation_new20_v3/contexts outputs/new20.jsonl
```

输出中的 `answer` 字段严格符合成员 A 的 `build_graph/retrieval/answer.schema.json`（含 `finding` 与独立 `sentence` 双类型引文、至多 3 条引文与 `limitations_zh`），并自动通过 `validate_answer(answer, context)` 路径与结构校验。

## 本地独立演示方式（无需 GraphFact 大文件）

macOS 上可双击 `启动演示.command`。使用 Python 3.13，首次在新机器运行会创建 .venv 并从 PyPI 安装依赖。完整版已包含模型、全量语料和向量索引。此后本地推理无需 API 密钥。若仅从源码开始，按以下步骤运行，首次编码全库需数分钟。

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m kgverify download
python -m kgverify.models
python -m kgverify serve --semantic --findings examples/findings.jsonl
```

打开 http://127.0.0.1:8765 。运行时优先检查页面顶部是否显示本地语义判定。命令行不指定模式时按本地依赖和权重自动选择，正式实验请显式传 `--semantic` 或 `--rules`。Python 直接调用时使用 `Verifier(..., semantic=True)`。详情见[语义核验](docs/语义核验.md)和[模型来源](licenses/模型来源.md)。

## 无依赖的基础规则演示

在项目根目录运行，需 Python 3.10 或更新版本。基础规则只适合检查接口或做对照，真实命题容易被大量拒答。

```sh
python3 -m kgverify serve --rules --corpus examples/corpus.jsonl --findings examples/findings.jsonl
```

打开 http://127.0.0.1:8765 ，用 Ctrl+C 停止。若端口被占用，加 `--port 8766`。内置语料是 SciFact 的 7 篇摘要，9 条研究发现由人工选取和整理，5 个命题用于检查功能。它们不构成正式实验。

| 试一试 | 观察重点 |
|---|---|
| Varenicline increased the odds of quitting compared with placebo. | 查看文献 5114940 的第 19 号原句及 OR 值 |
| Varenicline decreased the odds of quitting compared with placebo. | 只有变化方向改变，查看同一引文如何反驳命题 |
| Varenicline increased the odds of quitting in zebrafish compared with placebo. | 新增物种条件，查看为什么要拒绝下结论 |

## 接入全量数据

```sh
python3 -m kgverify download
python3 -m kgverify check --findings examples/findings.jsonl
python3 -m kgverify verify 'LPS increases protein succinylation.' --findings examples/findings.jsonl
python3 -m kgverify batch examples/claims.jsonl outputs/demo.jsonl --semantic --resume --findings examples/findings.jsonl
python3 -m kgverify serve --findings examples/findings.jsonl
```

下载命令只保存 `data/corpus.jsonl`，已存在时校验 SHA-256。全库共 5,183 篇论文、45,952 个摘要句。上述命令仍使用 9 条样例发现。拿到正式图谱后，将 `examples/findings.jsonl` 改为队友的文件路径，先运行 check 再启动服务。省略 `--findings` 可单独运行文本检索。修改数据后需重启服务。批量预测仅接受新的输出路径。

- 建图和评测同学先读 [接口约定](docs/接口.md)，参考 [图谱样例](examples/findings.jsonl) 和 [命题样例](examples/claims.jsonl)。
- Neo4j 导出见 [数据库接入](docs/Neo4j.md)。核验读取本地快照，可以复用同一版本做对照。
- 算法说明见 [证据检索](docs/检索.md) 和 [离线核验](docs/推理.md)。
- [成员 B 技术报告](docs/成员B技术报告.md) 含三分类演示与别名检索案例。下载语料后运行 `python3 -m kgverify.case` 可复现案例中的排序变化。
- 运行 `python3 -m unittest discover -v` 执行功能测试，不计算课程评测指标。

批量任务加 `--resume` 会在输出路径旁写入 .parts 目录。中断后重复原命令可复用同一套代码、输入、服务配置和语料下无警告的结果。请只复用可信的本地断点，服务端更新同名模型时请更换输出路径。正式文件已存在时拒绝覆盖。

## 可选大模型复核

显式传入 `--model` 才会调用模型。默认地址为本机 `http://127.0.0.1:11434/v1`。服务需支持 OpenAI 兼容的 chat completions 和 JSON 对象响应。使用外部服务时将 `KG_BASE_URL` 设为受信任的 HTTPS API 根路径（通常含 /v1），密钥通过环境变量 `KG_API_KEY` 提供。请勿将密钥写入仓库。启用后命题、候选原句和关联发现将发送给该服务。

```sh
python3 -m kgverify serve --semantic --findings examples/findings.jsonl --model YOUR_MODEL_ID --llm-parse
```

可选的 `--llm-parse` 在检索前额外调用一次模型，扩展检索用的主客体。模型可依据原句修正本地结论。程序检查标签、引用范围、重复引用和拒答格式，引用原文由本地语料回填。格式正确也可能误判语义，请复核证据。若请求失败，结果的 warning 会说明回退原因。没有候选时跳过最后复核。保存结果时保留 method 和 rules 以区分不同运行模式。

## 数据与边界

英文原始语料来自 Wadden 等人（2020）的 [SciFact 官方仓库](https://github.com/allenai/scifact) 和 [论文](https://aclanthology.org/2020.emnlp-main.609/)。摘要句沿用原始切分，个别数值或句子可能被截断。样例发现仅用于软件联调，别名或关系可能简化原文。NOINFO 表示当前候选不足以判定，不能证明世界上没有相关证据。
