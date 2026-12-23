# 成员A：数据与知识图谱交付

**正式入口：[../retrieve_evidence.py](../retrieve_evidence.py)。** 默认只读SQLite，无需模型API或运行Neo4j。

- [交接说明](../文档/交接说明.md)：成员B/C接入、文件结构、引用及Neo4j使用。
- [工作报告](../文档/数据与知识图谱构建_工作报告.md)：数据分析、标注、去重对齐、检索探索和结果。
- [正式检索模块](retrieval/README.md)：运行代码与检查记录。
- [探索过程索引](exploration/README.md)：保留的必要历史阶段与失败修正。

当前图谱：386,883个节点、922,893条关系。原SQLite及CSV含922,891条关系；`retrieval_v2/transition_edges.json`保存额外2条转换边，正式接口自动叠加。

| 任务 | 位置 |
|---|---|
| 论文标注规范、Schema、提示词 | annotation/spec/ |
| 最终原始标注 | annotation/runs/20261219_204942_gpt61sol_v1/annotations.jsonl |
| 实体最终结果 | entity/final/ |
| 图数据和导入代码 | kg_ready/bundle/、kg_ready/import_neo4j.py |
| 正式证据检索 | retrieval/；对外使用根目录入口 |
| 论文/发现索引与转换扩展 | retrieval_v2/search.sqlite、transition_edges.json |
| 原句索引与开发检查 | retrieval_v3/sentence_index.sqlite、report.json |
| 新20题冻结规则检查 | validation_new20_v3/README.md、coverage.csv |
| 旧检索与模型回答实验 | validation_20/、deepseek_20/、deepseek_20_v2/ |
| 本机Neo4j展示 | neo4j_local/启动图谱.cmd；http://127.0.0.1:18765 |
| 清理清单和恢复原始跟踪 | maintenance/cleanup_manifest.json、cleanup_handoff.py |

检索开发样本最终31/31标准句覆盖；另抽的新20题最终42/42标准句覆盖。均为小样本检索检查，不等于模型回答准确率或对任意新命题100%的保证；尚不能据此证明图谱优于文本RAG。

已精简失败的大型副本、重复调试数据和安装缓存，重要原始请求/响应经逐文件SHA-256核对后压缩保留。历史校验清单中有些一次性脚本已归档；当前交付以`handoff_manifest.json`和交接说明为准。
