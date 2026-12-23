# 检索v2与转换关系扩展

零大模型API完成本地索引、结构补充、20条盲检和完整性检查。DeepSeek复测单独存放在../deepseek_20_v2。

- retrieval_v2.py all：基于原kg_ready/bundle/graph.sqlite建立search.sqlite；应用transition_patch.json到本地Neo4j；对相同20题只用命题文本检索，再评分。
- search(index, text)只接收检索索引与文本，不接受金标准论文、标签或证据。规范化后的科学名称仅加分，不硬性排除其他写法。实体名称/aliases只作召回线索，不断言身份相同。
- 全图查找明确“converting X to Y”且X/Y均为唯一已存在来源实体、直接结果句共同出现的记录。只找到ApoE4→ApoE3一组，新增TRANSITION_FROM/TO两条边。未改原始发现、实体身份、原始SQLite、原CSV。
- transition_patch.json记录规则和证据；transition_edges.json记录实际新增边；neo4j_patch_status.json、live_neo4j_checks.json验证原各类计数不变。当前总节点386883、关系922893（原922891+新增2）。
- 图谱页面http://127.0.0.1:18765已接入新版检索、转换边和前后对比；启动方式仍为../neo4j_local/启动图谱.cmd。
- original_viewer/保留升级前页面和服务代码。install_viewer_v2.py与graph_service.py用于重现页面升级。
- development_iteration_01/_02保存本地开发过程：首次科学名称硬过滤遗漏同义表述，改为只加分；随后调整论文间发现名额，避免高排名论文挤掉低排名论文。纯本地迭代，未付费调用模型；这些已检查的20题属于开发回归，不是独立测试。
- check_retrieval_v2.py验证IL6/IL18区分、同一20题、无金标准检索输入、原句文本一致、转换实体已存在。checks.json是最终检查结果。
- progress.log持续记录各阶段、逐篇/逐题进度和结果。模型调用进度见../deepseek_20_v2/progress.log。

重复运行all会复用已完成索引并MERGE相同扩展边，不生成重复关系。原基线结果不覆盖。需要删除扩展时，只可按transition_edges.json中的id及dataset精确删除TRANSITION_FROM/TO，不删除节点或REFERENCES。

完整前后对比及剩余限制见../deepseek_20_v2/README.md。没有把所有结论句强行挂边，也没有按这20题标准答案补造研究发现。
