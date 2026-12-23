# Neo4j图谱已交付

全量386,883节点、922,891关系已导入并校验。图谱页面：http://127.0.0.1:18765 。关闭服务/重启后双击 neo4j_local/启动图谱.cmd；运行说明见neo4j_local/README.md；20条检索及核看结果见validation_20/README.md（从kg_ready访问上述路径均加../）。以下保留构图与导入说明。

# 知识图谱构建交付包

本轮大模型API调用为0。已完成实体上下文对齐、图结构转换、原文追溯和全量完整性校验；已导入本地Neo4j；SQLite备份图也可本地查询。

## 当前结果

- 原始论文：5,183篇；原句：45,952句。
- 原始实体记录：71,789条，全部保留为SourceEntity，每条都有唯一RESOLVES_TO指向。
- 对齐实体：58,455条。
- 补充明确物种来源：80条原始实体记录；统一既有物种写法：116条。
- 原文明确的gene/protein措辞细化类型：75条；上下文冲突：26条保守保留，不强行统一。
- 研究发现：48,275条，原始JSON完整保留。
- 图节点：386,883；图关系：922,891。
- 候选组：4,646，均不表示SAME_AS。保留待定关系不妨碍构图和检索。

物种只从明确的实体来源链接、实体名称前缀或原句紧邻措辞补充；不把实验宿主默认当成蛋白或细胞来源。类型只在原句明确写gene/protein且没有相反类型证据时细化。原始类型和原始文本始终保留。

这是一份带来源和不确定性边界的完整图数据，不声称已人工确认所有生物医学实体同一性。尚不明确的物种、类型、简称继续保留局部身份和候选关系；不能为了减少节点数猜测合并。

## 文件位置

| 文件 | 用途 |
|---|---|
| `bundle/graph.sqlite` | 已生成的本地图，标准库即可查询 |
| `bundle/nodes.csv` | 全量节点，id、label、properties_json |
| `bundle/relationships.csv` | 全量关系，id、source、target、type、properties_json |
| `bundle/manifest.json` | 计数、输入哈希、对齐和校验摘要 |
| `source_verification.json` | 全量逐条对照原始标注的验证结果 |
| `neo4j_dry_run.json` | 全量CSV、属性类型和引用的离线校验 |
| `demo_ApoE4.json` | 零API本地检索示例，含原句 |
| `../entity/final/entities.csv` | 本轮最终实体表 |
| `../entity/final/entity_mapping.csv` | 所有原始实体到最终实体的映射 |
| `../entity/final/finding_entity_links.csv` | 168,693条发现/实体引用的最终映射 |
| `../entity/final/context_evidence.jsonl` | 所有上下文补充/类型细化/冲突的证据记录 |
| `../entity/final/candidate_links.jsonl` | 最终实体之间的候选关系，不是同一性断言 |

`entity/results`、`entity/round2`及原始annotation全部保持不变。后续构图应优先使用`entity/final`与本包bundle，避免混用旧实体ID。`_review_archive`仅保留交付前本地转换修正的临时版本，不用于导入。

## 图结构

```mermaid
graph LR
  P[Paper] -->|HAS_FINDING| F[Finding]
  P -->|HAS_SENTENCE| S[Sentence]
  F -->|EVIDENCED_BY| S
  F -->|HAS_SUBJECT / HAS_OBJECT| G[ParticipantGroup]
  G -->|HAS_MEMBER| R[SourceEntity]
  F -->|REFERENCES| R
  R -->|RESOLVES_TO| E[Entity]
  R -->|HAS_FORM| L[LexicalForm]
  C[AlignmentCandidate] -->|HAS_CANDIDATE| E
```

`Finding.raw_json`完整保留原始研究发现，包括conditions、comparison、analysis、measurements、qualifiers、evidence、review_flags。常用方向、否定、关系类别等另有独立属性方便检索。Neo4j不直接存嵌套对象，因此嵌套内容以JSON字符串属性存储，由调用端解析，不依赖APOC。

`ParticipantGroup.combination`保留SINGLE、ALL_OF、ANY_OF、COMPOSITE、UNRESOLVED；HAS_MEMBER保留操作、方面、状态与成员序号。三个因子共同有效不会被误导出为三个因子各自都有效的三元组。

`LexicalForm`是检索入口。来源标注的aliases可以扩大召回，但不代表全库认证同义词；HAS_FORM及HAS_CANDIDATE均带identity_assertion=false，不生成未经确认的SAME_AS边。

`EVIDENCED_BY.roles_json`区分直接结果句和上下文句。所有原句保留0基句号，可从发现回到原始论文。

## 不安装Neo4j也能检查

在本目录运行：

```powershell
python .\query_graph.py --text ApoE4 --limit 5
python .\import_neo4j.py
```

第一条只查询本地SQLite，返回候选发现与原句，不输出支持/反驳标签。第二条默认离线检查CSV，不连接数据库、不产生数据库写入。

可加`--doc-id 4709641 --entity-type PROTEIN`按文献和实体类型限定。附带的demo_ApoE4.json使用该限定，测试图连通性与出处追溯，不作为自主检索准确率实验。

## 导入Neo4j

本机已完成Neo4j实库导入并验证各类计数。日常打开 ../neo4j_local/启动图谱.cmd；以下为手动导入其他数据库的用法：

```powershell
python -m pip install "neo4j>=5,<7"
python .\import_neo4j.py --execute --uri bolt://localhost:7687 --user neo4j --database neo4j
```

密码会交互输入，或从NEO4J_PASSWORD环境变量读取；不用Openlux密钥，也不调用任何大模型。URI、用户名、数据库名根据实际环境填写。Neo4j驱动只用于数据库通信。

导入按label/type分批，用命名空间ID和MERGE实现可重入，不清空已有数据库。中断后可重新运行同一命令；每批事务会检查处理条数，最后检查数据库中的节点和关系总数。日志写入neo4j_import_progress.log。所有节点都带dataset=`scifact_v1_2dad77882e`，可与其他数据区分。

官方驱动说明：[事务与写入](https://neo4j.com/docs/python-manual/current/transactions/)、[查询数据库](https://neo4j.com/docs/python-manual/current/query-simple/)。本包不要求任何模型推理API。

## 校验范围

1. 5,183篇文档、71,789条原始实体、48,275条原始发现逐条对照，JSON内容一致。
2. 96,550个主语/宾语分组及其全部成员、操作、状态保留。
3. 45,952句原文与句号完整保留，证据角色一致。
4. 外键、唯一ID、CSV端点、计数及属性类型检查通过。
5. ApoE4方向与否定、PrP的493/百万人及联合因素分组回归检查通过。

这些校验确认转换完整性和可追溯性，不等于对全部科学结论重新做了人工语义核验。

## GitHub开发版

节点和关系CSV保留在本机，GitHub分发同一图谱的`bundle/graph.sqlite`。需要Neo4j导入时先执行`python build_graph/kg_ready/export_neo4j_csv.py`恢复CSV，再按上文导入；不调用模型API。
