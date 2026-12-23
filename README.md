# GraphFact

基于细粒度生物医学知识图谱的科学事实核验课程项目。成员A已完成数据与知识图谱构建，后续由成员B/C接入核验与实验。

- [开发交接说明](文档/交接说明.md)：目录、接口、引用规则、Neo4j接入。
- [构建工作报告](文档/数据与知识图谱构建_工作报告.md)：标注、实体对齐、检索探索及结果。
- [模块入口](build_graph/README.md)；对外接口为根目录`retrieve_evidence.py`。

## 下载与运行

大文件通过Git LFS保存。请先安装Git LFS，再执行：

```powershell
git lfs install
git clone https://github.com/xiaoa33/GraphFact.git
cd GraphFact
git lfs pull
python retrieve_evidence.py --prepare --rebuild-access
python retrieve_evidence.py --claim "Converting apoE4 to apoE3 by gene editing prevents the pathology associated with apoE4 in human iPSCderived neurons." --context-only --output evidence.json
```

默认检索使用Python标准库SQLite，无需模型API密钥或Neo4j服务。当前Python3.12已验证。不要仅下载含LFS指针的源码ZIP后直接运行。

## 仓库内容

包含原始数据、最终标注、实体映射、图谱快照、检索索引、关键探索代码和检查结果。三个大文件通过LFS分发，合计约913MiB；其他必要的小文件直接由Git保存。

本地原始请求响应归档、逐篇标注与状态的重复副本、凭据、第三方安装环境和临时进程文件不分发。聚合的`annotations.jsonl`已保留全部5,183篇最终标注，无需重新付费标注。

Neo4j导入CSV可从同一SQLite快照离线恢复，无需模型API：

```powershell
python build_graph/kg_ready/export_neo4j_csv.py
python build_graph/kg_ready/import_neo4j.py
```

第二条为离线校验；实际导入按交接说明配置Neo4j并加`--execute`。CSV已有时导出脚本拒绝覆盖，可另设`--output-dir`。原文来源为SciFact，相关说明保留在`raw_data/data/`。
