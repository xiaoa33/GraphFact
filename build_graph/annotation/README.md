# SciFact论文全量结构化标注

模型：gpt-6.1-sol；接口：https://api.openlux.ai/v1。

先完成3篇pilot并检查结果，再后台执行全量标注。使用Python标准库调用OpenAI兼容接口；_vendor提供JSON Schema校验依赖。

目录：spec保存字段规范、schema和提示词；data保存冻结的原始输入副本；runs每次实验独立存放结果。

API Key保存在.secrets/api_key.dpapi，使用Windows当前用户DPAPI加密，不写入代码、配置、请求文件或日志。也可从进程环境变量OPENLUX_API_KEY读取。不要提交.secrets到版本库。

当前任务路径见current_run.txt。查看progress.log及live_status.json；初始化、逐篇完成、重试、60秒心跳、命题核验和最终状态均有记录。annotations/*.json为逐篇通过结构校验的结果；annotations.jsonl在阶段结束聚合。原始请求、响应及每次校验结果分别保留在requests和audit_requests。summary.json统计实际结果与接口报告的Token，包含失败重试开销，不推测货币费用。

断点续跑：python graph_pipeline.py --run-dir "任务绝对路径" --supervise

同一任务只能启动一个worker。恢复时重新校验已有成功记录，只请求未完成或失败的论文；不得修改冻结的输入、schema、prompt及代码。修改需建立新任务目录，不能混入旧版本结果。

50条命题从有人工证据的训练样本中固定随机抽取。先标注这些命题涉及的论文，产出证据覆盖报告，再完成其余论文。抽取请求始终仅含论文及schema，不含命题、标签或金标准证据；金标准仅出现在单独的覆盖核验请求中。此核验不代表自主检索或事实核验准确率，也不用于反向篡改抽取结果。

所有论文均进行JSON Schema、实体/句号引用、实体原文片段和数值原文校验。语义抽查为50条训练命题，由同一指定模型另次独立请求完成，仍需与人工金标准区别。语义复核发现遗漏/失真会如实报告，不伪装成通过。

UNUSABLE、NO_ASSERTIONS是有效抽取结果，不是API失败，也不是SciFact的NOINFO。异常文本不自动删除。失败记录、阻塞的命题核验、UNUSABLE和警告均独立统计。若认证、余额或模型不可用，任务PAUSED；不切换模型。

supervisor处理进程异常退出的有限重启；不会在余额不足等PAUSED状态无限重试。Windows退出登录、关机或断网期间不能保证持续计算，重启后按上述命令恢复。退出助手监视不会终止后台进程。


## 整理后的使用说明

标注已经完成，成员B/C直接使用最终annotations.jsonl和根目录retrieve_evidence.py，不需再次执行全量标注。requests与audit_requests已校验压缩到run目录的原始请求响应_归档.zip；若要核查旧响应或重跑原始响应统计，先运行python build_graph/maintenance/cleanup_handoff.py --restore-traces恢复。逐篇成功标注与state缓存继续保留。

GitHub开发版保留聚合的完整`annotations.jsonl`，原始请求归档与逐篇annotations/state重复副本仅保存在本机。克隆后不需要恢复旧请求或重新标注即可进行图谱检索。
