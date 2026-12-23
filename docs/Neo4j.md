# 从 Neo4j 导出研究发现

导出器从现有图谱读取研究发现，生成符合 [SciFact 核验接口](接口.md) 的 UTF-8 JSONL。请传入建图时使用的 `corpus.jsonl`。常规核验直接读取导出文件，Neo4j 驱动只在导出时需要安装。

## 准备连接

```sh
python3 -m pip install 'neo4j>=5.26,<7'
export NEO4J_URI='neo4j+s://your-host.example:7687'
export NEO4J_USER='scifact_reader'
export NEO4J_DATABASE='neo4j'
# 在 Bash 或 Zsh 中执行，随后输入密码并回车
read -rs NEO4J_PASSWORD
export NEO4J_PASSWORD
```

`NEO4J_URI`、`NEO4J_USER` 和 `NEO4J_PASSWORD` 必填。`NEO4J_DATABASE` 可省略，届时连接该用户的主数据库。远程连接应使用 `neo4j+s://` 或 `bolt+s://`。请使用数据库侧仅有读取权限的账号，将密码保存在环境变量中，避免放进 URI、查询文件或版本库。 [Neo4j 驱动连接配置](https://neo4j.com/docs/api/python-driver/current/api.html#driver-configuration)

## 默认图结构和查询

| 节点或关系 | 属性与含义 |
|---|---|
| `Document` | `doc_id` 为 SciFact 原始整数文献 ID |
| `Sentence` | `sent_id` 为原始摘要数组的零起始下标，`text` 可存逐字符一致的原句 |
| `Finding` | 存全图唯一字符串 `id` 和必填列 `subject`、`relation`、`object`，可存 `subject_aliases`、`object_aliases`、`conditions`、`numbers` 四个字符串列表 |
| `(Document)-[:HAS_SENTENCE]->(Sentence)` | 文献对应摘要原句 |
| `(Finding)-[:SUPPORTED_BY]->(Sentence)` | 每条发现连接一条主证据句，一句可以关联多条发现 |

```cypher
MATCH (f:Finding)-[:SUPPORTED_BY]->(s:Sentence)<-[:HAS_SENTENCE]-(d:Document)
RETURN f.id AS id, d.doc_id AS doc_id, s.sent_id AS sent_id,
       f.subject AS subject, f.relation AS relation, f.object AS object,
       f.subject_aliases AS subject_aliases, f.object_aliases AS object_aliases,
       f.conditions AS conditions, f.numbers AS numbers, s.text AS text
ORDER BY doc_id, sent_id, id
```

运行 `python3 -m kgverify.neo4j_export --print-query` 可直接获取当前模板，无需安装驱动或连接数据库。

## 导出

先准备输出目录，并选择一个新文件名。

```sh
python3 -m kgverify.neo4j_export --corpus data/corpus.jsonl --output outputs/findings.jsonl
python3 -m kgverify check --corpus data/corpus.jsonl --findings outputs/findings.jsonl
unset NEO4J_PASSWORD
```

如果图结构不同，给导出命令加上 `--query-file /path/to/export.cypher`，使用自己审核过的 UTF-8 文件。文件应包含一条直接返回列的只读 Cypher，例如按上表将相关属性用 `AS` 映射为接口列名。导出器没有自定义参数绑定，查询开头也无需添加 `EXPLAIN` 或 `PROFILE`。必填列为 `id`、`doc_id`、`sent_id`、`subject`、`relation`、`object`。字段类型和关系取值以接口文档为准。可选列允许缺失或为 Cypher `null`，额外列会丢弃，零行结果会生成空文件。

导出器在只读路由的事务中先用 `EXPLAIN` 检查 Neo4j 是否将语句分类为只读。执行后再次检查查询类型和更新计数，关闭事务时回滚。数据库侧的只读权限负责限制写入。只使用已审核的查询，尤其应检查查询调用的过程和外部数据源。 [Neo4j 只读路由](https://neo4j.com/docs/python-manual/current/transactions/#_request_routing) · [查询执行摘要](https://neo4j.com/docs/python-manual/current/result-summary/)

导出数据先写入目标目录内的临时文件，由 `io.load` 校验字段、唯一 ID、引用句号与原句。校验通过后，以硬链接原子发布，目标目录所在文件系统需支持硬链接。若目标已经存在或有并发进程先创建了该路径，已有文件会保留。

无需数据库即可测试导出流程。

```sh
python3 -m unittest tests.test_export -v
```
