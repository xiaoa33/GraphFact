# Neo4j本地图谱

当前已导入并核对：386,883个节点，922,891条关系，涵盖5,183篇论文、48,275条研究发现、58,455个归一实体。零大模型API调用。

## 打开图谱

双击本目录的 `启动图谱.cmd`，自动启动数据库和浏览页面：<http://127.0.0.1:18765>。输入英文实体或命题，点击节点查看实体、发现和证据原文，滚轮缩放、拖动空白平移。

Neo4j Browser：<http://localhost:7474/browser/>。运行 `open_neo4j_browser.ps1` 可把项目专用密码复制到剪贴板并打开登录页。用户名neo4j，连接bolt://localhost:7687，数据库neo4j。密码为随机生成、当前Windows用户DPAPI加密保存在password.dpapi，不使用论文标注API Key。

浏览页面通过本机Python服务实时查询Neo4j，不是静态示意图。示例仅显示检索到的局部子图；页顶是全库数量。关闭网页不会停止数据库；关机后数据保留，下次双击启动文件恢复。未注册开机服务。

## 验证结果

20条固定训练命题：8 SUPPORT、8 CONTRADICT、4 NOINFO，随机种子20261221。只将命题文本传入检索；标准论文、证据、标签仅在抽样及检索后评分时使用。

16条有标准证据命题，前1/5/10篇论文命中分别为 8/16、13/16、14/16；研究发现关联标准证据命中 14/16，全部标准句覆盖 12/16。

完整报告：`../validation_20/README.md`；逐条结果、检索论文、关联实体、发现和证据：`../validation_20/report.json`及case_*.json。全库各类计数校验：`../validation_20/neo4j_integrity.json`。

后续逐条核看见 `../validation_20/核看与未命中分析.md`：命题164疑似标准标签/证据不一致，413、466、1042涉及比较条件、证据范围或关联→干预推断，不能由命中直接判真伪。8个未被返回发现覆盖的标准句全部存在于全图：6句对应论文未被召回，另2句原抽取没有显式Finding证据链接，未见导入丢失。这些定向诊断不回填原盲检分数，也未按标准答案补链。

这是检索与证据回溯的功能验证，不是自动真伪判定准确率。NOINFO不代表命题为假；检索失败也不能据此判假。候选实体不作为SAME_AS。图谱保留原论文出处和联合因素分组，论文间矛盾不通过强行合并消除。

## 文件与运行

- setup_local_neo4j.py：下载/配置独立Java21、Neo4j Community5.26.35和Python驱动；官方HTTPS下载记录、SHA256见runtime.json（本地校验摘要，不宣称厂商签名验证）。
- import_local.py：调用已有kg_ready/import_neo4j.py，MERGE支持重复运行；无需重导已完成图。
- graph_service.py、index.html：只读的本地可视化与验证结果页面；start_graph.py/ps1、启动图谱.cmd负责启动。
- neo4j/：程序、conf、data、logs；java/：本项目便携JDK；_vendor/：驱动。全部实际文件在本项目目录。
- runtime.json中的英文路径是 `C:/Users/xiamu/Documents/Codex/scifact-neo4j-local` 目录联接，指向本目录，用于绕过Neo4j Windows启动脚本中文路径问题，不是另一份数据。移动目录后需更新联接和runtime.json。
- 数据库仅监听127.0.0.1：7687/7474；网页127.0.0.1：18765。堆上限640MB，页缓存192MB，适应当前电脑内存。
- 导入进度：`../kg_ready/neo4j_import_progress.log`；运行/安装：progress.log；验证：`../validation_20/progress.log`。日志历史保留初次启动路径修正和关机后连接失败，后续FINISHED/当前实测状态优先。

## 可直接在Neo4j Browser执行

```cypher
MATCH (f:Finding)-[r:EVIDENCED_BY]->(s:Sentence)
WHERE f.doc_id = 4709641
RETURN f,r,s LIMIT 50;
```

```cypher
MATCH p=(f:Finding)-[:REFERENCES]->(:SourceEntity)-[:RESOLVES_TO]->(e:Entity)
WHERE toLower(e.name) CONTAINS 'apoe4'
RETURN p LIMIT 40;
```

节点意义：Paper论文、Sentence原文句（句号从0开始）、Finding研究发现、SourceEntity论文内实体、Entity归一实体、ParticipantGroup联合因素组、LexicalForm名称线索、AlignmentCandidate待定候选。Finding的raw_json保留完整原始字段；方向、否定、物种等可回溯。


## 检索v2与同20题复测

新版检索与2条转换边已启用；当前节点386883、关系922893（原始关系922891不变）。详细改动见retrieval_v2/README.md；完整改进前后对照见deepseek_20_v2/README.md及comparison.csv；原deepseek_20和validation_20结果保留。Neo4j页面新增前后对比，下文旧计数指升级前基线。


## 原句补全v3：零API验收

检索已增加原句通道、前后2句补全、原句优先的48000字符预算以及独立原句引用。相同20条开发命题中，候选与最终上下文均覆盖31/31条标准句；16条有标准证据命题全部覆盖。与模型回答正确率不同，本轮未重新调用DeepSeek。详见retrieval_v3/README.md和comparison.csv；原v1/v2结果保留。


## 正式交接接口

展示服务已改为调用项目根目录retrieve_evidence.py，检索实现不再依赖历史v2/v3脚本。跨机器优先使用该入口的SQLite方式；本目录是本机演示运行时，含Windows专用路径与凭据配置，不作为可直接复制的通用运行环境。完整接入见../../文档/交接说明.md。
