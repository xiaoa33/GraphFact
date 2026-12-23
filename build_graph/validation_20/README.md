# Neo4j：20条命题初步验证

零大模型API调用。检索输入仅为命题文本；标准出处、证据和标签不进入检索函数。固定随机种子20261221，从训练集分层抽样：8支持、8反驳、4无信息。

16条有标准证据的命题：论文命中@1=8/16，@5=13/16，@10=14/16；通过研究发现→EVIDENCED_BY命中证据的命题14/16，全部标准句覆盖12/16。

全库校验：386883节点，922891关系，各类型计数均与导入清单一致；无证据关联的发现0条。

这只能证明图谱存储、检索和证据回溯可运行，不是命题真伪准确率。NOINFO四条不计入有标准证据的召回分母。未命中如实保留，不按正确答案补检索。

## 命题109 · SUPPORT
An M2-like phenotype in brown adipose tissue macrophages is quickly induced by cold exposure.

前10论文命中：True；发现关联证据命中：True；标准句命中1/1。

检索前3论文：14865329, 4319174, 29381091

图谱发现：论文4319174 / f4：Catecholamines secreted by alternatively activated adipose tissue macrophages induce thermogenic gene expression in brown adipose tissue in the reported mouse response to cold.
方向=INCREASE；极性=AFFIRMED
实体：catecholamines, thermogenic gene expression, cold temperature, brown adipose tissue, adipose tissue macrophages, mice

原文句5（0起始，result_sentence_ids）：Exposure to cold temperature rapidly promoted alternative activation of adipose tissue macrophages, which secrete catecholamines to induce thermogenic gene expression in brown adipose tissue and lipolysis in white adipose tissue.
原文句4（0起始，context_sentence_ids）：Here we report in mice an unexpected requirement for the interleukin-4 (IL-4)-stimulated program of alternative macrophage activation in adaptive thermogenesis.

## 命题119 · CONTRADICT
Antidepressants increase the severity of migraines.

前10论文命中：True；发现关联证据命中：True；标准句命中2/3。

检索前3论文：5691302, 14566771, 15984735

图谱发现：论文14606752 / f2：Tricyclics significantly reduced the number of headache attacks from migraine compared with placebo.
方向=DECREASE；极性=AFFIRMED
实体：placebo, number of headache attacks from migraine, migraine, tricyclic antidepressants

原文句3（0起始，context_sentence_ids）：Studies reviewed Randomised trials of adults receiving tricyclics as only treatment for a minimum of four weeks.   

原文句1（0起始，context_sentence_ids）：DESIGN Meta-analysis.   

原文句6（0起始，result_sentence_ids）：Tricyclics significantly reduced the number of days with tension-type headache and number of headache attacks from migraine than placebo (average standardised mean difference -1.29, 95% confidence interval -2.18 to -0.39 and -0.70, -0.93 to -0.48) but not compared with selective serotonin reuptake inhibitors (-0.80, -2.63 to 0.02 and -0.20, -0.60 to 0.19).

## 命题159 · SUPPORT
BRCA 1 mutation carriers' risk of breast and ovarian cancer depends on where the mutation is located.

前10论文命中：True；发现关联证据命中：True；标准句命中1/2。

检索前3论文：2015126, 9394119, 24144677

图谱发现：论文9394119 / f12：Mutations conferring nonsense-mediated decay were associated with differential breast or ovarian cancer risks for both BRCA1 and BRCA2 mutation carriers.
方向=UNSPECIFIED；极性=AFFIRMED
实体：BRCA1, Mutations conferring nonsense-mediated decay, breast cancer, ovarian cancer, BRCA2

原文句16（0起始，result_sentence_ids）：Mutations conferring nonsense-mediated decay were associated with differential breast or ovarian cancer risks and an earlier age of breast cancer diagnosis for both BRCA1 and BRCA2 mutation carriers.   

原文句2（0起始，context_sentence_ids）：DESIGN, SETTING, AND PARTICIPANTS Observational study of women who were ascertained between 1937 and 2011 (median, 1999) and found to carry disease-associated BRCA1 or BRCA2 mutations.

## 命题164 · SUPPORT
Bariatric surgery increases rates of colorectal cancer.

前10论文命中：True；发现关联证据命中：True；标准句命中1/1。

检索前3论文：5824985, 18872233, 40949706

图谱发现：论文5824985 / f13：No association was detected between bariatric surgery and cancer in the matched cohort.
方向=UNSPECIFIED；极性=NEGATED
实体：bariatric surgery, cancer

原文句4（0起始，context_sentence_ids）：All 3,882 patients registered in the database and with bariatric surgery on or before 31 December 2014 were included and matched by propensity score to 3,882 obese patients without surgery.
原文句3（0起始，context_sentence_ids）：METHODS AND FINDINGS This was an observational retrospective cohort study using data from the United Kingdom Clinical Practice Research Datalink.
原文句5（0起始，context_sentence_ids）：The main outcome measures were change in weight and body mass index over 4 y; incident diagnoses of type 2 diabetes mellitus (T2DM), hypertension, angina, myocardial infarction (MI), stroke, fractures, obstructive sleep apnoea, and cancer; mortality; and resolution of hypertension and T2DM.
原文句11（0起始，result_sentence_ids）：No association was detected between bariatric surgery and fractures, cancer, or stroke.

## 命题224 · NOINFO
Cancer-associated fibroblasts (CAFs) are constituents of tumor microenvironments

前10论文命中：None；发现关联证据命中：None；标准句命中0/0。

检索前3论文：10812605, 952111, 32742683

图谱发现：论文10812605 / f5：Cancer-associated fibroblasts (CAFs) modulate the tumor microenvironment.
方向=UNSPECIFIED；极性=AFFIRMED
实体：cancer-associated fibroblasts, tumor microenvironment

原文句1（0起始，result_sentence_ids）：Such cancer-associated fibroblasts (CAFs) modulate the tumor microenvironment and influence the behavior of neoplastic cells in either a tumor-promoting or tumor-inhibiting manner.

## 命题286 · SUPPORT
Converting apoE4 to apoE3 by gene editing prevents the pathology associated with apoE4 in human iPSCderived neurons.

前10论文命中：True；发现关联证据命中：True；标准句命中1/1。

检索前3论文：4709641, 15347087, 47018050

图谱发现：论文4709641 / f5：Converting ApoE4 to ApoE3 by gene editing rescued the ApoE4-associated phenotypes of elevated tau phosphorylation, increased Aβ production, and GABAergic neuron degeneration in human iPSC-derived neurons.
方向=DECREASE；极性=AFFIRMED
实体：induced pluripotent stem cells, GABAergic neuron degeneration, amyloid-β, apolipoprotein E4, tau, gene editing, human neurons

原文句1（0起始，context_sentence_ids）：Using human neurons derived from induced pluripotent stem cells that expressed apolipoprotein E4 (ApoE4), a variant of the APOE gene product and the major genetic risk factor for AD, we demonstrated that ApoE4-expressing neurons had higher levels of tau phosphorylation, unrelated to their increased production of amyloid-β (Aβ) peptides, and that they displayed GABAergic neuron degeneration.
原文句2（0起始，context_sentence_ids）：ApoE4 increased Aβ production in human, but not in mouse, neurons.
原文句3（0起始，result_sentence_ids）：Converting ApoE4 to ApoE3 by gene editing rescued these phenotypes, indicating the specific effects of ApoE4.

## 命题326 · NOINFO
Deletion of ATM and Rad3 related protein leads to acute tissue loss.

前10论文命中：None；发现关联证据命中：None；标准句命中0/0。

检索前3论文：40349336, 25827024, 19912367

图谱发现：论文40349336 / f8：Histological and genetic analyses indicate that ATR deletion in adult mice causes acute cellular loss in tissues in which continuous cell proliferation is required for maintenance.
方向=UNSPECIFIED；极性=AFFIRMED
实体：tissues, ATR, mice, cellular loss

原文句3（0起始，result_sentence_ids）：Histological and genetic analyses indicate that ATR deletion causes acute cellular loss in tissues in which continuous cell proliferation is required for maintenance.
原文句2（0起始，context_sentence_ids）：Here we show that eliminating ATR in adult mice leads to defects in tissue homeostasis and the rapid appearance of age-related phenotypes, such as hair graying, alopecia, kyphosis, osteoporosis, thymic involution, fibrosis, and other abnormalities.

## 命题413 · CONTRADICT
Female carriers of the Apolipoprotein E4 (APOE4) allele have decreased risk for dementia.

前10论文命中：True；发现关联证据命中：True；标准句命中1/1。

检索前3论文：6947286, 18852643, 20937018

图谱发现：论文6309659 / f9：The association of a longer reproductive period with dementia risk was most pronounced in APOE epsilon4 carriers; the adjusted rate ratio comparing >39 with <34 reproductive years was 4.20 (95% CI, 1.97-8.92).
方向=INCREASE；极性=AFFIRMED
实体：natural menopause, reproductive period, dementia, APOE epsilon4, women, Diagnostic and Statistical Manual of Mental Disorders, Revised Third Edition criteria

原文句7（0起始，context_sentence_ids）：RESULTS During 21 046 person-years of follow-up (median follow-up, 6.3 years), 199 women developed dementia, including 159 who developed AD.
原文句4（0起始，context_sentence_ids）：PARTICIPANTS A total of 3601 women aged 55 years or older who did not have dementia at baseline (1990-1993) and had information on age at menarche, age at menopause, and type of menopause.
原文句12（0起始，result_sentence_ids）：Risk of dementia associated with a longer reproductive period was most pronounced in APOE epsilon4 carriers (adjusted RR for >39 reproductive years compared with <34 reproductive years, 4.20 [95% CI, 1.97-8.92] for dementia and 3.42 [95% CI, 1.51-7.75] for AD), whereas in noncarriers, no clear association with dementia or AD was observed.   

原文句9（0起始，context_sentence_ids）：However, after adjusting for multiple covariates, women with natural menopause and more reproductive years had an increased risk of dementia (adjusted rate ratio [RR] for women with >39 reproductive years [highest quartile] compared with <34 reproductive years [lowest quartile], 1.78; 95% confidence interval [CI], 1.12-2.84).
原文句6（0起始，context_sentence_ids）：MAIN OUTCOME MEASURES Incidence of dementia, based on Diagnostic and Statistical Manual of Mental Disorders, Revised Third Edition criteria, and AD, based on National Institute of Neurological Disorders and Stroke/Alzheimer's Disease and Related Disorders Association criteria, compared by quartiles of reproductive period among women with natural menopause.   

原文句3（0起始，context_sentence_ids）：DESIGN AND SETTING The Rotterdam Study, a population-based prospective cohort study conducted in the Netherlands.   


## 命题466 · CONTRADICT
Genomic sequences involved in alternative splicing responsible for Hutchinson-Gilford progeria syndrome (HGPS) are abundant in the ''progerinonly'' allele of Lmna knock-in models.

前10论文命中：True；发现关联证据命中：True；标准句命中3/3。

检索前3论文：34747208, 22544171, 14178995

图谱发现：论文22544171 / f1：Hutchinson-Gilford progeria syndrome is a childhood premature aging disease caused by a spontaneous point mutation in lamin A.
方向=UNSPECIFIED；极性=AFFIRMED
实体：Hutchinson-Gilford progeria syndrome, spontaneous point mutation in lamin A

原文句0（0起始，result_sentence_ids）：Hutchinson-Gilford progeria syndrome (HGPS) is a childhood premature aging disease caused by a spontaneous point mutation in lamin A (encoded by LMNA), one of the major architectural elements of the mammalian cell nucleus.

## 命题547 · SUPPORT
IL-10 production by monocytes inhibits CD4 + T cell response.

前10论文命中：True；发现关联证据命中：True；标准句命中2/2。

检索前3论文：10648422, 23342845, 14386505

图谱发现：论文10648422 / f12：Microbial products inhibit T cell function by upregulating PD-1 levels and IL-10 production by monocytes after binding of PD-1 by PD-L1.
方向=DECREASE；极性=AFFIRMED
实体：Programmed death-1, interleukin-10, microbial products, programmed death ligand-1, T cell function, monocytes

原文句5（0起始，result_sentence_ids）：We describe a new function for PD-1 whereby microbial products inhibit T cell expansion and function by upregulating PD-1 levels and IL-10 production by monocytes after binding of PD-1 by PD-L1.

## 命题548 · SUPPORT
IL-6 signaling plays a major role in atherosclerotic cardiovascular disease.

前10论文命中：False；发现关联证据命中：False；标准句命中0/3。

检索前3论文：17421851, 24998637, 2130391

图谱发现：论文17421851 / f7：The results suggest a major role for IL-18 in atherosclerotic plaque destabilization leading to acute ischemic syndromes.
方向=UNSPECIFIED；极性=AFFIRMED
实体：atherosclerotic plaque destabilization, Interleukin (IL)-18, acute ischemic syndromes

原文句7（0起始，result_sentence_ids）：CONCLUSIONS These results suggest, for the first time, a major role for IL-18 in atherosclerotic plaque destabilization leading to acute ischemic syndromes.
原文句3（0起始，context_sentence_ids）：IL-18 was highly expressed in the atherosclerotic plaques compared with control normal arteries and was localized mainly in plaque macrophages.
原文句5（0起始，context_sentence_ids）：To examine the role of IL-18 in atherosclerosis, we determined the relation between IL-18 mRNA expression and signs of plaque instability using real-time quantitative PCR.
原文句4（0起始，context_sentence_ids）：IL-18 receptor was also upregulated in plaque macrophages and endothelial cells, suggesting potential biological effects.
原文句6（0起始，context_sentence_ids）：Interestingly, significantly higher levels of IL-18 mRNA were found in symptomatic (unstable) plaques than asymptomatic (stable) plaques (P<0.01).   

原文句2（0起始，context_sentence_ids）：METHODS AND RESULTS In the present study, we examined stable and unstable human carotid atherosclerotic plaques retrieved by endarterectomy for the presence of IL-18 using reverse transcription-polymerase chain reaction (PCR), Western blot, and immunohistochemical techniques.

## 命题563 · CONTRADICT
In British Men, haplogroup I decreases risk of cardiovascular disease.

前10论文命中：True；发现关联证据命中：True；标准句命中1/1。

检索前3论文：2867345, 8780599, 27466734

图谱发现：论文2867345 / f6：The association between haplogroup I and increased risk of coronary artery disease was independent of traditional cardiovascular and socioeconomic risk factors; cohort-specific adjusted estimates were not reported.
方向=INCREASE；极性=AFFIRMED
实体：men, West of Scotland Coronary Prevention Study, coronary artery disease, British Heart Foundation Family Heart Study, Y chromosome, haplogroup I

原文句2（0起始，context_sentence_ids）：METHODS We genotyped 11 markers of the male-specific region of the Y chromosome in 3233 biologically unrelated British men from three cohorts: the British Heart Foundation Family Heart Study (BHF-FHS), West of Scotland Coronary Prevention Study (WOSCOPS), and Cardiogenics Study.
原文句7（0起始，context_sentence_ids）：Carriers of haplogroup I had about a 50% higher age-adjusted risk of coronary artery disease than did men with other Y chromosome lineages in BHF-FHS (odds ratio 1·75, 95% CI 1·20-2·54, p=0·004), WOSCOPS (1·45, 1·08-1·95, p=0·012), and joint analysis of both populations (1·56, 1·24-1·97, p=0·0002).
原文句4（0起始，context_sentence_ids）：We then examined associations between common Y chromosome haplogroups and the risk of coronary artery disease in cross-sectional BHF-FHS and prospective WOSCOPS.
原文句8（0起始，result_sentence_ids）：The association between haplogroup I and increased risk of coronary artery disease was independent of traditional cardiovascular and socioeconomic risk factors.

## 命题992 · SUPPORT
Pyridostatin deregulates G2/M progression.

前10论文命中：True；发现关联证据命中：True；标准句命中1/1。

检索前3论文：16472469, 38131471, 33638477

图谱发现：论文16472469 / f11：PDS induces deregulated G2/M progression in HR-defective cells.
方向=UNSPECIFIED；极性=AFFIRMED
实体：pyridostatin, homologous recombination, G2/M progression

原文句5（0起始，result_sentence_ids）：Remarkably, PDS reduces proliferation of HR-defective cells by inducing DSB accumulation, checkpoint activation, and deregulated G2/M progression and by enhancing the replication defect intrinsic to HR deficiency.

## 命题1025 · NOINFO
Reduced levels of lipolysis leads to higher P38 phosphorylation in adipose tissue.

前10论文命中：None；发现关联证据命中：None；标准句命中0/0。

检索前3论文：17933691, 4319174, 39187170

图谱发现：论文17933691 / f5：Muscle progenitor-derived adipocytes performed lipolysis at levels similar to subcutaneous adipose tissue progenitor-derived adipocytes.
方向=UNSPECIFIED；极性=AFFIRMED
实体：fibro/adipogenic progenitors, muscle progenitor-derived adipocytes, subcutaneous adipose tissue progenitor-derived adipocytes, lipolysis

原文句4（0起始，context_sentence_ids）：Here fibro/adipogenic progenitors were isolated from a panel of 15 human muscle biopsies on the basis of the specific cell-surface immunophenotype CD15+/PDGFRα+CD56-.
原文句7（0起始，result_sentence_ids）：Similarly, basic adipocyte functions, such as triglyceride synthesis and lipolysis occurred at levels similar to those observed with subcutaneous adipose tissue progenitor-derived adipocytes.
原文句5（0起始，context_sentence_ids）：This allowed investigations of their differentiation into adipocytes and the cellular functions of terminally differentiated adipocytes.

## 命题1042 · CONTRADICT
Repressing IL-18 has negative effects on atherosclerotic lesion composition and progression.

前10论文命中：True；发现关联证据命中：True；标准句命中2/2。

检索前3论文：13923069, 17421851, 4303939

图谱发现：论文17421851 / f7：The results suggest a major role for IL-18 in atherosclerotic plaque destabilization leading to acute ischemic syndromes.
方向=UNSPECIFIED；极性=AFFIRMED
实体：atherosclerotic plaque destabilization, Interleukin (IL)-18, acute ischemic syndromes

原文句7（0起始，result_sentence_ids）：CONCLUSIONS These results suggest, for the first time, a major role for IL-18 in atherosclerotic plaque destabilization leading to acute ischemic syndromes.
原文句3（0起始，context_sentence_ids）：IL-18 was highly expressed in the atherosclerotic plaques compared with control normal arteries and was localized mainly in plaque macrophages.
原文句5（0起始，context_sentence_ids）：To examine the role of IL-18 in atherosclerosis, we determined the relation between IL-18 mRNA expression and signs of plaque instability using real-time quantitative PCR.
原文句4（0起始，context_sentence_ids）：IL-18 receptor was also upregulated in plaque macrophages and endothelial cells, suggesting potential biological effects.
原文句6（0起始，context_sentence_ids）：Interestingly, significantly higher levels of IL-18 mRNA were found in symptomatic (unstable) plaques than asymptomatic (stable) plaques (P<0.01).   

原文句2（0起始，context_sentence_ids）：METHODS AND RESULTS In the present study, we examined stable and unstable human carotid atherosclerotic plaques retrieved by endarterectomy for the presence of IL-18 using reverse transcription-polymerase chain reaction (PCR), Western blot, and immunohistochemical techniques.

## 命题1087 · CONTRADICT
Sildenafil worsens erectile function in men who experience sexual dysfunction as a result of the use of SSRI antidepressants.

前10论文命中：True；发现关联证据命中：True；标准句命中2/2。

检索前3论文：39281140, 27466734, 2496002

图谱发现：论文39281140 / f11：Improvements in erectile function and other aspects of sexual function with sildenafil may allow patients to maintain adherence with effective antidepressant treatment.
方向=UNSPECIFIED；极性=AFFIRMED
实体：selective and nonselective serotonin reuptake inhibitor (SRI) antidepressants, adherence with effective antidepressant treatment, sexual dysfunction

原文句10（0起始，result_sentence_ids）：These improvements may allow patients to maintain adherence with effective antidepressant treatment.
原文句9（0起始，context_sentence_ids）：CONCLUSION In our study, sildenafil effectively improved erectile function and other aspects of sexual function in men with sexual dysfunction associated with the use of SRI antidepressants.

## 命题1212 · NOINFO
The deregulated and prolonged activation of monocytes has deleterious effects in chronic infectious conditions.

前10论文命中：None；发现关联证据命中：None；标准句命中0/0。

检索前3论文：23901235, 5572127, 463533

图谱发现：论文23901235 / f2：Prolonged release of IL-1β from activated microglia has a deleterious effect on hippocampal neurons.
方向=UNSPECIFIED；极性=AFFIRMED
实体：interleukin-1β, activated microglia, hippocampal neurons

原文句2（0起始，result_sentence_ids）：Prolonged release of interleukin-1β (IL-1β) from activated microglia has a deleterious effect on hippocampal neurons and is implicated in the impaired neurogenesis and cognitive dysfunction associated with aging, Alzheimer's disease and depression.

## 命题1220 · SUPPORT
The generation of reactive oxygen species by activated oncogenes contributes to the increased genomic instability of leukaemia cells.

前10论文命中：False；发现关联证据命中：False；标准句命中0/3。

检索前3论文：35543846, 6308416, 6609935

图谱发现：论文23887844 / f4：Increases in reactive oxygen species following an apoptotic insult lead to activation of cytochrome c.
方向=INCREASE；极性=AFFIRMED
实体：cytochrome c, reactive oxygen species

原文句3（0起始，result_sentence_ids）：We report that the pro-apoptotic activity of cytochrome c is influenced by its redox state and that increases in reactive oxygen species (ROS) following an apoptotic insult lead to the oxidation and activation of cytochrome c. In healthy neurons and cancer cells, however, cytochrome c is reduced and held inactive by intracellular glutathione (GSH), generated as a result of glucose metabolism by the pentose phosphate pathway.

## 命题1347 · CONTRADICT
Upon viral challenge, influenza-specific memory CD4+ T cells greatly diminish the early production of inflammatory chemokines in the lung.

前10论文命中：True；发现关联证据命中：True；标准句命中1/1。

检索前3论文：19005293, 3835423, 40365566

图谱发现：论文19005293 / f3：During influenza infection, the enhancement of lung innate inflammatory cytokine and chemokine production by the memory CD4+ T-cell response leads to early control of virus.
方向=UNSPECIFIED；极性=AFFIRMED
实体：lung, innate inflammatory cytokines and chemokines, influenza infection, viral control

原文句2（0起始，result_sentence_ids）：We found that the response of memory, but not naive, CD4+ T cells enhances production of multiple innate inflammatory cytokines and chemokines (IICs) in the lung and that, during influenza infection, this leads to early control of virus.

## 命题1373 · CONTRADICT
Walking in traffic areas in London improves lung function in elderly adults.

前10论文命中：True；发现关联证据命中：True；标准句命中4/4。

检索前3论文：21003930, 2248870, 40164383

图谱发现：论文21003930 / f18：The authors interpret short-term exposure to traffic pollution as preventing the beneficial cardiopulmonary effects of walking in people with COPD, ischaemic heart disease, and those free from chronic cardiopulmonary diseases.
方向=DECREASE；极性=AFFIRMED
实体：traffic pollution, healthy volunteers, chronic obstructive pulmonary disease, ischaemic heart disease, beneficial cardiopulmonary effects of walking

原文句15（0起始，result_sentence_ids）：INTERPRETATION Short-term exposure to traffic pollution prevents the beneficial cardiopulmonary effects of walking in people with COPD, ischaemic heart disease, and those free from chronic cardiopulmonary diseases.


## 检索后的核看

详见 [核看与未命中分析.md](核看与未命中分析.md)。命题164疑似标签/证据不一致；413、466、1042有比较条件或证据范围限制。8个未被返回结果覆盖的标准句均存在于全图。核看与金标准定向诊断未修改盲检分数。
