# 新20条命题：冻结v3的检索覆盖验证

开发集抽20条都有标准证据的命题；排除旧20题及早先50题核查用过的标准论文，新批次内部也不共用标准论文。随机种子2026122301，未按结果换题。v3代码、索引、48,000字符预算与±2句规则均保持不变。

## 结果

| 指标 | 新20题 |
|---|---:|
| 标准论文命中@1 | 14/20 |
| 标准论文命中@5 | 18/20 |
| 标准论文命中@10 | 20/20 |
| 候选证据至少命中一条标准句 | 20/20 |
| 候选证据找齐全部标准句 | 20/20 |
| 最终上下文至少命中一条标准句 | 20/20 |
| 最终上下文找齐全部标准句 | 20/20 |
| 最终标准句覆盖 | 42/42 |
| 模型API调用 | 0 |

## 逐题

| 题号 | 命题 | 标准句数 | 候选命中 | 最终命中 | 最终全部覆盖 |
|---|---|---:|---:|---:|---|
| 53 | ALDH1 expression is associated with poorer prognosis in breast cancer. | 1 | 1 | 1 | 是 |
| 133 | Assembly of invadopodia is triggered by focal generation of phosphatidylinositol-3,4-biphosphate and the activation of the nonreceptor tyrosine kinase Src. | 2 | 2 | 2 | 是 |
| 141 | Auditory entrainment is strengthened when people see congruent visual and auditory information. | 6 | 6 | 6 | 是 |
| 163 | Bariatric surgery has a positive impact on mental health. | 2 | 2 | 2 | 是 |
| 185 | Breast cancer development is determined exclusively by genetic factors. | 2 | 2 | 2 | 是 |
| 233 | Cell autonomous sex determination in somatic cells does not occur in Galliformes. | 3 | 3 | 3 | 是 |
| 249 | Chenodeosycholic acid treatment reduces whole-body energy expenditure. | 3 | 3 | 3 | 是 |
| 513 | High cardiopulmonary fitness causes increased mortality rate. | 1 | 1 | 1 | 是 |
| 589 | In young and middle-aged adults, current or remote uses of ADHD medications do not increase the risk of serious cardiovascular events. | 3 | 3 | 3 | 是 |
| 718 | Low nucleosome occupancy correlates with low methylation levels across species. | 1 | 1 | 1 | 是 |
| 784 | MicroRNA is involved in the regulation of Neural Stem Cell (NSC) differentiation and proliferation dynamic homeostasis | 1 | 1 | 1 | 是 |
| 823 | N348I mutations cause resistance to zidovudine (AZT). | 1 | 1 | 1 | 是 |
| 845 | Neutrophil extracellular traps (NETs) are released by ANCA-stimulated neutrophils. | 1 | 1 | 1 | 是 |
| 904 | PDPN promotes efficient motility along stromal surfaces by activating the C-type lectin receptor to rearrange the actin cytoskeleton in dendritic cells. | 1 | 1 | 1 | 是 |
| 922 | Patients in stable partnerships have a faster progression from HIV to AIDS. | 2 | 2 | 2 | 是 |
| 1024 | Recurrent mutations occur frequently within CTCF anchor sites adjacent to oncogenes. | 1 | 1 | 1 | 是 |
| 1274 | The tip of the inner tube of the toxic type VI secretion system (T6SS) antibacterial effector in Escherichia coli (E. coli) carries toxic effector proteins. | 3 | 3 | 3 | 是 |
| 1290 | There is an inverse relationship between hip fractures and statin use. | 4 | 4 | 4 | 是 |
| 1352 | Upregulation of mosGCTL-1 is induced upon infection with West Nile virus. | 2 | 2 | 2 | 是 |
| 1382 | aPKCz causes tumour enhancement by affecting glutamine metabolism. | 2 | 2 | 2 | 是 |

## 未覆盖情况

这批样本未发现标准句遗漏；不能据此认定所有新命题都能100%覆盖。

只把命题文本传给检索；先完成并冻结整批检索，再对照金标准评分。仅检索覆盖，不运行模型回答。图谱已包含全体语料，因此“新批次”指未参与调试的新命题及新标准论文，并非图谱之外的新文献。

文件：sample_20.json为固定样本；queries.json仅id与文本；blind_retrieval_20.json为评分前冻结结果；contexts/为最终上下文；report.json与coverage.csv为评分；checks.json为检查；source_snapshots/与frozen_sources.json用于复核未修改算法。
