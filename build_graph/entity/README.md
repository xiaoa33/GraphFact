# 零API实体汇总

输入是已有的论文标注，不重新抽取摘要。代码只使用Python标准库，没有网络请求、API客户端、模型加载或凭据读取。

## 先看哪个文件

- `results/entities.csv`：用表格查看汇总实体，按来源记录数排序。
- `results/汇总说明.md`：统计结果和合并边界。
- `results/entities.jsonl`：后续构图使用的实体、别名和来源表。
- `results/entity_mapping.csv`：`doc_id + local_entity_id`到全局实体ID的完整映射。
- `results/finding_entity_links.csv`：每条研究发现引用哪些汇总实体；具体主宾语/条件角色保留在原始标注中。
- `results/candidate_groups.jsonl`：尚未合并的同名、别名及大小写候选，含物种/类型冲突等原因。
- `results/entities_raw.jsonl`：带出处和发现引用的原始实体汇总表。
- `results/validation_report.json`：输出完整性检查。
- `progress.log`：本地作业进度和最终退出状态。

原始标注在`../annotation/runs/20261219_204942_gpt61sol_v1/annotations.jsonl`。原始发现、实体名称、证据及警告均未改写；修改合并规则只需重建映射。

## 规则

名称只做Unicode NFC及空白归一，保留大小写、标点、希腊字母、数字和突变位点。物种只来自`organism_text`，不从宿主或疾病猜测。human/humans/Homo sapiens、mouse/mice/Mus musculus及rat/rats/Rattus norvegicus作固定写法归一，完整映射保存于`results/rules.json`。

同名、同类型、相同来源范围可合并。原文明示别名完整保留，但不同主名称之间只产候选，不自动合并：例如“invasive cancers”可能只是某篇论文中对宫颈癌的简称，并不是全库通用的等价名称。大小写差异、短缩写、多义别名等同样只产候选。

基因、蛋白、GENE_OR_PROTEIN、RNA、遗传变异、细胞缺少明确物种时只在本论文内合并；POPULATION、OTHER及实体歧义记录保留文档范围。不同类型或明确物种不自动合并。候选组不代表同一实体，保留候选不要求下一步调用API。

全局ID是本规则产生的`ent_...`标识，不是外部生物医学本体ID。当前结果是一版保守实体索引，不声称完成全部语义消歧。

## 重现

```powershell
python .\aggregate_entities.py --input "..\annotation\runs\20261219_204942_gpt61sol_v1\annotations.jsonl" --out ".\rerun_v1"
```

会拒绝覆盖已有results。规则、输入与代码SHA-256见summary.json；输出完成后可运行对应目录中的校验脚本。当前任务耗时和计数以results/summary.json为准。

`_review_archive`是交付前检查中收紧别名规则前的归档，不能用于构图；正式结果只取`results`。

## 第二轮候选分级（已完成）

当前优先查看round2目录：本轮处理报告.md、候选分级.csv、未确定事项.csv、entities.csv。首轮results保留，不覆盖。

本轮59007条实体变为58480条，减少527条；候选组432组整体合并、294组保留分开、4354组仍含待定关系。候选组内部可能有部分已合并关系，分组统计不能当作实体减少数量。

代码：classify_entity_candidates.py；完整性校验与中文报告生成：validate_round2.py。逐对判定、合并簇、首轮到本轮映射与原文定义出处均在round2保存。API调用为0。

本轮发现短名自身来源缺少同文定义，故未新增跨长短名缩写合并。别名汇总不能直接当作全库SAME_AS关系。

## 最新交付

后续构图优先使用final目录；完整导入包与说明见../kg_ready/README.md。results与round2为保留的前序结果。

