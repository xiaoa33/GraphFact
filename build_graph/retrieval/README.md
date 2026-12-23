# 正式检索实现

对外入口为项目根目录`retrieve_evidence.py`。快速接入见[交接说明](../../文档/交接说明.md)，方法与结果见[工作报告](../../文档/数据与知识图谱构建_工作报告.md)。

| 文件 | 职责 |
|---|---|
| `engine.py` | 科学名称规范化、论文排序、双通道句子候选、±2邻句、预算打包 |
| `store.py` | 只读SQLite图访问、Neo4j访问，以及真实边/原句读取 |
| `service.py` | 公共API、配置、连接生命周期与完整发现读取 |
| `citations.py` | 两类引用校验及示例系统指令，不判定语义真伪 |
| `apply_overlay.py` | 在导入原CSV后，补充2条已核查的转换边；默认不写数据库 |
| `check_release.py` | 用原开发20题与新20题核对正式接口和冻结v3的一致性 |
| `release_checks.json` | 40题回归结果；不是新模型评测 |
| `backend_parity.json` | SQLite/Neo4j样例与完整发现字段一致性检查 |
| `graph_access.sqlite` | 可再生的原图邻接缓存；不改变原图数据 |

在项目根目录执行：

```powershell
python retrieve_evidence.py --prepare
python retrieve_evidence.py --claim "Pyridostatin deregulates G2/M progression." --context-only --output evidence.json
```

默认SQLite仅使用标准库，不需要模型API密钥或运行Neo4j。Neo4j方式需要安装`requirements-neo4j.txt`中的驱动并配置自己的连接信息。

正式模块不导入历史v2/v3脚本，不读取命题标签或标准证据。它复用了经过检查的索引数据与v3算法，并通过40题回归验证候选与最终句集合一致。历史版本及其数据仍在原目录中，供复查探索过程。

默认参数：前10论文、最多50个来源发现、±2句、48,000个紧凑JSON字符；模型上下文中的发现描述会让位于原句。字符上限不是token上限。公开函数接受英文命题，不自动翻译或生成真假标签。
