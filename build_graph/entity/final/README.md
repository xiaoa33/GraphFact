# 最终实体对齐结果

本目录覆盖全部71,789条来源实体，供知识图谱构建使用。最终图数据、导入脚本和完整说明见../../kg_ready/README.md。

entities.csv / entities.jsonl：最终实体；entity_mapping.csv：来源实体到最终ID；finding_entity_links.csv：发现引用；context_evidence.jsonl：物种、类型、冲突的原文依据；candidate_links.jsonl：未断言同一性的候选关系。

未确定的同名实体保留区别。所有原始实体均在图中保留SourceEntity节点，原始标注未改写。不能把candidate_links或reported_aliases直接转为SAME_AS。
