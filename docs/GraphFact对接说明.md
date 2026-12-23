# 成员 B 对接成员 A（GraphFact）说明

本文说明成员 B 核验模块（`kgverify`）如何直接对接成员 A 交付的 [`GraphFact`](https://github.com/xiaoa33/GraphFact)（详见成员 A `文档/交接说明.md`），覆盖运行方式、多维度核验约束、双类型引文校验及与成员 C 的评测接口。

## 1. 对接架构与入口

成员 A 正式交付的知识图谱规模为 5,183 篇论文、45,952 句原文、48,275 条细粒度研究发现、58,455 个归一实体（386,883 节点、922,893 关系，命名空间 `scifact_v1_2dad77882e`，检索接口版本 `v3-final`）。

`kgverify/graphfact.py` 提供 `GraphFactClient` 与 `GraphFactVerifier`，直接调用成员 A 根目录的 `retrieve_evidence.py`：

- 检索入口：复用同一个 `EvidenceRetriever(project_root=..., backend="sqlite"|"neo4j")` 实例，调用 `kg.retrieve(claim, budget_chars=48000)`；
- 细节补充：通过 `kg.get_finding(doc_id, "fN")` 读取完整原始发现中的 `measurements`、`relation.modality`、`relation.significance` 与 `qualifiers`；
- 引文校验：所有输出（含本地规则、本地语义与大模型复核）统一通过成员 A `build_graph/retrieval/citations.py` 的 `validate_answer(answer, context)` 结构校验，确保 `status == "PASSED"`。

## 2. 运行命令

### 2.1 连接完整 GraphFact 仓库（需先完成 LFS 拉取与邻接索引准备）

先在 `GraphFact` 仓库目录执行成员 A 说明中的初始化：

```sh
git lfs pull
python retrieve_evidence.py --prepare --rebuild-access
```

随后在本项目目录通过 `--graphfact` 接入（支持 `sqlite` 与 `neo4j` 两种后端）：

```sh
# 单条命题核验（完整结果含 answer、citation_validation、multi_dim_checks）
.venv/bin/python -m kgverify verify \
  --graphfact /path/to/GraphFact \
  --semantic \
  "Converting apoE4 to apoE3 by gene editing prevents the pathology associated with apoE4 in human iPSCderived neurons."

# 仅输出严格符合 GraphFact answer.schema.json 的答案对象
.venv/bin/python -m kgverify verify \
  --graphfact /path/to/GraphFact \
  --semantic --answer-only \
  "IL-6 signaling plays a major role in atherosclerotic cardiovascular disease."

# 批量命题核验（支持 --resume 断点续跑与可选 --model 大模型复核）
.venv/bin/python -m kgverify batch \
  --graphfact /path/to/GraphFact \
  --semantic --resume \
  claims_dev.jsonl outputs/graphfact_dev.jsonl

# 启动中文交互式研究工作台（自动切换为 GraphFact 规模与双类型引文视图）
.venv/bin/python -m kgverify serve \
  --graphfact /path/to/GraphFact \
  --semantic --port 8765
```

若使用 Neo4j 后端，配置成员 A 约定的 `NEO4J_URI`、`NEO4J_USER`、`NEO4J_PASSWORD`、`NEO4J_DATABASE` 后加 `--backend neo4j`。

### 2.2 直接核验已保存的 GraphFact 上下文 JSON（无需 913 MiB LFS 大文件）

对于成员 A 已导出的 `context` JSON（如本仓库附带的 `examples/graphfact_context.json` 或 `GraphFact/build_graph/validation_new20_v3/contexts/*.json`），可直接离线核验并用成员 A 的 `citations.py` 复核：

```sh
# 单文件核验并只输出 answer.schema.json 格式
.venv/bin/python -m kgverify verify-context --semantic --answer-only examples/graphfact_context.json > answer.json

# 使用成员 A 官方校验脚本复核引用结构
python /path/to/GraphFact/build_graph/retrieval/citations.py \
  --context examples/graphfact_context.json \
  --answer answer.json

# 批量核验上下文目录
.venv/bin/python -m kgverify batch-context --semantic \
  /path/to/GraphFact/build_graph/validation_new20_v3/contexts \
  outputs/new20_verified.jsonl
```

Python 调用：

```python
from kgverify.graphfact import GraphFactVerifier

with GraphFactVerifier("/path/to/GraphFact", backend="sqlite", semantic=True) as verifier:
    result = verifier.verify("IL-6 signaling plays a major role in atherosclerotic cardiovascular disease.")
    answer = result["answer"]              # 符合 answer.schema.json
    check = result["citation_validation"]  # {"status": "PASSED", ...}
```

## 3. 落实成员 A《交接说明》第 7 节的核心语义约束

| 成员 A 要求 | 成员 B 实现（`kgverify/graphfact.py`） |
|---|---|
| 保留物种、细胞、场景、比较组、联合因素与统计口径 | 解析 `conditions`（`biological_systems`、`cell_types_or_lines`、`setting`、`populations`）、`comparisons`、`entities.taxon` 与 `get_finding` 的 `measurements` 进行逐项比对，不匹配时拦截并记录在 `multi_dim_checks` 与 `limitations_zh` |
| 不得把 `ALL_OF` 拆成独立作用 | 检测到 `subject.combination == "ALL_OF"` 或 `object.combination == "ALL_OF"` 时，若命题为单因素或未完整覆盖联合参与方，触发 `all_of_joint_factor` / `all_of_incomplete_match` 阻止误判 |
| 不得把 `NEGATED+INCREASE` 直接改写为 `DECREASE` | `map_finding_relation` 显式映射为 `not_increase` / `not_decrease`，不与 `decrease` / `increase` 混同，遇到反向改写触发 `negated_increase_not_decrease` |
| 区分相关性（`ASSOCIATION`）与干预效应（`EFFECT`） | 命题主张干预/因果而发现仅为 `ASSOCIATION` 时，触发 `association_not_effect` 保持保守 |
| 区分 `CURRENT_RESULT` 与 `PRIOR_WORK` / `AUTHOR_INTERPRETATION` | 非当前研究结果标记 `origin_prior_work` / `origin_author_interpretation`，不直接作为当前论文实证结论 |
| 区分语气与显著性 | 读取 `get_finding` 的 `modality`（`TENTATIVE` / `CONDITIONAL`）与 `significance`（`NOT_SIGNIFICANT`），保守拒答 |
| 不把候选别名当成全局实体等同 | 仅使用 `context.entities` 中成员 A `entity/final` 归一实体及原句文本核验，不引入未验证别名 |
| 邻句不是自动成立的支持证据 | `retrieval_role == "neighbor_context"` 的句子仅作为阅读背景挂载到 `context`，不进入确定性判定投票 |
| 图文协同与双类型合法引用 | 优先以 Finding 关联的真实 `EVIDENCED_BY` 原句（`result_sentence_ids` + `context_sentence_ids`）处理跨句指代与条件补全，并输出 `kind="finding"` 或独立 `kind="sentence"`（不含 `finding_id`），最多 3 条，全部通过 `validate_answer` |

## 4. 联调实测结果（成员 A 冻结样本，零参数调优）

在未对成员 A 样本做任何阈值调优、零外部大模型调用（仅本地量化 ONNX 模型）条件下：

1. **成员 A 根目录示例（`examples/graphfact_context.json`，ApoE4 基因编辑命题）**：
   - 单句 `4709641:3` 因跨句指代（`these phenotypes`）且未重复物种/细胞条件，纯单句 NLI 仅给 `0.0021` 支持分；
   - 接入成员 A 的细粒度发现 `4709641/f5`（关联句 `4709641:1`、`4709641:3` 及 `conditions.B1`）后，成员 B 图文协同模块输出 `SUPPORT`，引用 `{"kind":"finding","finding_id":"4709641/f5","doc_id":4709641,"sentence_ids":[1,3]}`；
   - 经成员 A 官方 `build_graph/retrieval/citations.py` 校验返回 `{"status": "PASSED", "finding_citations": 1, "independent_sentence_citations": 0, "checked_sentences": ["4709641:1", "4709641:3"]}`。
2. **成员 A 冻结检索 20 题（`validation_new20_v3/contexts/*.json`，已在成员 A `sample_20.json` 披露）**：
   - 引用结构校验（成员 A `citations.py`）：**20 / 20 全部 PASSED**；
   - 离线本地模型给出确定性引文的 9 题中，引文命中标注原句 **7 / 9（77.8%）**；标签直接匹配 7 / 20（其余多保守输出 `NOINFO`，适合作为成员 C 对照实验中的本地轻量基线，并可进一步通过 `--model` 启用大模型按成员 A `SYSTEM` 提示词对 48k 上下文进行完整复核）。
   - 遵循成员 A 交接第 7 节要求：这 20 题仅用于接口与引用结构联调，未用于调参；成员 C 正式评测时请披露该 20 题 ID 并在剩余验证集样本上单独报告主实验指标。
