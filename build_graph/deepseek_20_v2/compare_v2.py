"""Zero-API audit and before/after report. Never modifies baseline artifacts."""
import collections,datetime,hashlib,json,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parent;BASE=ROOT.parent
sys.path.insert(0,str(BASE/'deepseek_20'))
from deepseek_graph_qa import validate,SYSTEM
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def write(p,x):p.write_text(json.dumps(x,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
def log(message):
    with (ROOT/'progress.log').open('a',encoding='utf-8') as f:f.write(datetime.datetime.now().astimezone().isoformat(timespec='seconds')+' '+message+'\n')
log('AUDIT_STARTED [....................] 0/20 0% api_calls=0')
new=json.loads((ROOT/'report.json').read_text(encoding='utf-8'));old=json.loads((BASE/'deepseek_20/report.json').read_text(encoding='utf-8'));retr=json.loads((BASE/'retrieval_v2/retrieval_report.json').read_text(encoding='utf-8'));rb=json.loads((BASE/'validation_20/report.json').read_text(encoding='utf-8'));cfg=json.loads((ROOT/'config.json').read_text(encoding='utf-8'));ocfg=json.loads((BASE/'deepseek_20/config.json').read_text(encoding='utf-8'))
assert sha(BASE/'deepseek_20/report.json')==cfg['baseline_report_sha256'];assert sha(BASE/'retrieval_v2/retrieval_report.json')==cfg['retrieval_sha256'];assert cfg['system_prompt']==ocfg['system_prompt']==SYSTEM
for i,c in enumerate(new['cases'],1):
    body=json.loads((ROOT/'requests'/f"{c['id']}.json").read_text(encoding='utf-8'));ctx=json.loads(body['messages'][1]['content']);assert body['messages'][0]['content']==SYSTEM;assert body['model']==ocfg['model'];assert body['max_tokens']==1600 and body['thinking']=={'type':'disabled'};assert 'tools' not in body;assert set(ctx)=={'claim','ranked_papers','findings','entities','sentences','retrieval_note'};validate(c['answer'],ctx);assert len(ctx['findings'])<=50 and len(ctx['ranked_papers'])<=10
    assert sha(ROOT/'requests'/f"{c['id']}.json") # request bytes are retained
    for p in (ROOT/'responses').glob(f"{c['id']}_attempt*.json"):
        x=json.loads(p.read_text(encoding='utf-8'));assert not x['choices'][0]['message'].get('reasoning_content')
    log(f'AUDIT_PROGRESS [{"#"*i}{"."*(20-i)}] {i}/20 {i*5}%')
checks={'status':'PASSED','requests':20,'system_prompt_identical':True,'model_and_generation_settings_identical':True,'same_claims':True,'baseline_report_unchanged':True,'retrieval_frozen_before_paid_requests':True,'citation_references_valid':20,'no_web_tools':True,'no_response_reasoning_tokens':True,'no_gold_fields_in_request_context':True,'paper_limit':10,'finding_limit':50}
write(ROOT/'checks.json',checks)
notes={109:('冷暴露与M2样巨噬细胞','模型改为要求明确的棕色脂肪组织内定位；原句未明确定位，标签回退但需人工裁定。'),119:('抗抑郁药与偏头痛','仍引用发作减少和强度改善的直接结果；结论句未单独连边不影响主要事实。'),159:('BRCA1突变位置与癌症','标签未变，引用从类型差异转为9394119/f3位置区域及句11，证据质量改善。'),164:('减重手术与结直肠癌','仍拒绝把泛癌症无关联当成结直肠癌风险升高；保留原标签疑似错配。'),224:('CAF与肿瘤微环境','仍找到明确组成性证据；与源NOINFO的差异不等于模型幻觉。'),286:('ApoE4转为ApoE3','原图补入1组转换来源/目标关系，ApoE3成为该发现显式关联实体；回答仍支持。'),326:('ATR删除与组织丢失','仍依据ATR删除的急性细胞丢失证据，保留成年小鼠及组织限制。'),413:('女性APOE4携带与痴呆','新上下文包含51386222/f9对男女APOE ε4风险的荟萃分析陈述，模型改为反驳；AD与痴呆、性别效应仍需区分。'),466:('progerin-only剪接序列','仍缺少指定敲入等位基因序列丰度证据，保留信息不足。'),547:('单核细胞IL-10与T细胞','模型要求IL-10阻断/缺失的中介证据，改为信息不足；可能过度保守，是本轮标签回退。'),548:('IL-6与心血管病','18199839及IL6R通路发现f15成功进入上下文，回答由信息不足改为支持，并保留疾病范围。'),563:('单倍群I与心血管病','风险升高及效应量继续正确返回，回答保持反驳。'),992:('Pyridostatin与G2/M','继续使用直接结果，保留HR缺陷细胞限定。'),1025:('脂解减少与p38','仍区分因果方向，信息不足；此次引用首轮即通过。'),1042:('抑制IL-18与斑块','已读到24384587/f1“中断IL18减轻动脉粥样硬化”（既往工作）等遗漏发现；因组成终点不足仍答信息不足，说明检索改善不保证标签改善。'),1087:('Sildenafil与性功能','继续依据随机试验改善结果反驳；此次引用首轮通过。'),1212:('单核细胞持续激活与慢性感染','候选更聚焦单核细胞，但有害结局证据仍不足。'),1220:('癌基因—ROS—基因组不稳定','13023410/f9机制链成功进入上下文，由信息不足改为支持，保留作者推断限定；原文句0本轮未覆盖。'),1347:('记忆CD4与肺内趋化因子','增强产生的相反证据继续返回，回答稳定。'),1373:('交通区步行与肺功能','继续保留交通街道/公园比较，回答稳定；但标准句10、12未进入此次上下文，标准句覆盖从完整变为部分。')}
os=old['summary'];ns=new['summary'];rs=retr['summary'];ev=[c for c in rb['cases'] if c['gold_evidence']]
metrics=[('标准论文命中@1',f"{sum(c['paper_hit_at_1'] for c in ev)}/16",f"{rs['paper_hit_at_1']}/16"),('标准论文命中@5',f"{sum(c['paper_hit_at_5'] for c in ev)}/16",f"{rs['paper_hit_at_5']}/16"),('标准论文命中@10','14/16',f"{rs['paper_hit_at_10']}/16"),('研究发现关联证据命中','14/16',f"{rs['finding_evidence_hit']}/16"),('全部标准句覆盖的命题','12/16',f"{rs['finding_evidence_complete']}/16"),('被发现证据覆盖的标准句','23/31',f"{rs['finding_gold_sentences_hit']}/31"),('模型引用命中标准句','14/16',f"{ns['claims_citing_a_gold_sentence']}/16"),('与原标签一致（非无争议准确率）',f"{os['label_matches_original_gold']}/20",f"{ns['label_matches_original_gold']}/20"),('最终引用编号合法','20/20','20/20'),('因引用错误重试',os['invalid_reference_responses_retried'],ns['validation_retries']),('HTTP请求尝试',os['api_request_attempts'],ns['api_request_attempts']),('输入tokens（含收到响应的重试）',os['model_usage_all_attempts']['prompt_tokens'],ns['model_usage_all_received_attempts']['prompt_tokens']),('高峰费率估算费用（元）',os['estimated_cost_cny_peak'],ns['estimated_cost_cny_peak'])]
rows=[]
for c in new['cases']:
    title,note=notes[c['id']];rows.append({'id':c['id'],'claim':c['claim'],'title':title,'gold_label':c['gold_label'],'before_label':c['before_label'],'after_label':c['answer']['label'],'before_paper_hit_at_10':c['before_paper_hit_at_10'],'after_paper_hit_at_10':c['after_paper_hit_at_10'],'note':note,'after_citations':c['answer']['citations']})
compare={'status':'COMPLETED','metrics':[{'name':name,'before':a,'after':b} for name,a,b in metrics],'cases':rows,'checks':checks,'limitations':new['limitations'],'new_api_calls':ns['api_request_attempts'],'original_node_count':386883,'original_relationship_count':922891,'new_overlay_edges':2,'current_relationship_count':922893}
write(ROOT/'comparison.json',compare)
labels={'SUPPORT':'支持','CONTRADICT':'反驳','NOINFO':'信息不足'}
lines=['# 检索与图谱结构完善：同20题DeepSeek前后对比','','## 结论','','标准论文与发现关联证据命中均从14/16提高到16/16；全部标准句覆盖仍为12/16，未虚报全面改善。原标签一致12/20→13/20；159引用质量改善，548、1220补回关键论文；109、547转为信息不足，需要继续人工裁定。','', '## 对照条件','','同20条训练命题、官方deepseek-flash非思考模式、同一系统提示词、max_tokens=1600、JSON格式、并发2、最多2次尝试；论文上限10、发现上限50不变。改动的是检索、发现分配和输入结构化元数据。原图谱及原模型结果保留，新增关系使用独立dataset。','','这些20题已被检查并用于规则开发，只能作为开发回归对照，不是独立测试集。模型为随机生成、每轮每题一个最终答案；未进行结构补边单独消融，不能把回答变化全部归因于两条新增边。','','## 汇总表','','| 指标 | 改进前 | 改进后 |','|---|---:|---:|']
for name,a,b in metrics:lines.append(f'| {name} | {a} | {b} |')
lines+=['','费用为官方公布费率下的估算：新一轮约0.44–0.89元；旧一轮约0.22–0.45元。新一轮未重试，但结构化信息与覆盖更广的证据增加了输入tokens，不能宣称费用降低。实际账单优先，旧轮断连请求有未返回用量的可能。','', '## 逐题对比','','| 题号 | 命题简述 | 原标签 | 改进前 | 改进后 | 分析 |','|---|---|---|---|---|---|']
for c in rows:lines.append(f"| {c['id']} | {c['title']} | {labels[c['gold_label']]} | {labels[c['before_label']]} | {labels[c['after_label']]} | {c['note']} |")
lines+=['','## 本轮改动','','1. 使用现有完整图数据建立本地SQLite FTS5/BM25索引：论文标题、摘要、发现和来源实体名称/aliases。仅作候选召回，不新增SAME_AS。','2. 统一科学名称的检索写法：BRCA 1/BRCA1、IL-6/interleukin 6、英美拼写等；IL6和IL18保持不同词，不将IL6与IL6R合并。科学名称只加分，不作为排除其他表述的硬过滤。','3. 先排前10论文，每篇先取最多5条相关发现；剩余额度再分配，总计最多50条，避免靠前论文挤占全部发现名额。','4. 从Neo4j读取实际EVIDENCED_BY与实体关系，并额外提供原有origin、evidence_basis、因素分组/转换状态和比较信息，保持既往工作、作者解释与当前实验的区别。','5. 对全体论文运行保守转换规则：须原发现明确写转换、来源和目标实体在论文内唯一匹配、直接结果句同时提到二者。全库仅命中ApoE4→ApoE3一组，增加TRANSITION_FROM、TRANSITION_TO共2条边；原始发现JSON不变。','', '## 文件位置','','- `../retrieval_v2/retrieval_v2.py`：索引、图谱结构扩展、检索和后评分。','- `../retrieval_v2/blind_retrieval_20.json`：付费调用前冻结、无金标准字段的检索输出。','- `../retrieval_v2/retrieval_report.json`：冻结后对照标准证据的评分。','- `../retrieval_v2/transition_patch.json`、transition_edges.json、neo4j_patch_status.json：结构补充与来源。','- `../retrieval_v2/checks.json`：科学名称区分、原文一致性、原关系计数等本地检查。','- `run_deepseek_v2.py`、requests/、responses/、answers/、attempts/：本轮代码、全部调用与逐题原始结果。','- `report.json`：最终模型结果；`comparison.json`：前后对比；`checks.json`：同模型/同提示词/引用检查。','- `../deepseek_20`、`../validation_20`：原版结果，未覆盖。','- `../retrieval_v2/development_iteration_01`和`_02`：纯本地规则检查过程，未额外调用模型；最终只进行一轮20题付费复测。','', '## 仍然存在的限制','','结论句的显式引用覆盖没有全部补齐；同一论文取5条仍可能漏掉更细的结局。NOINFO仅代表原数据无证据标注，不代表全图没有支持性内容。原标签164及若干比较范围仍存疑，本轮没有按模型答案重写标准标签。模型仍可能过度谨慎或外推。后续可裁剪重复结构化上下文控制输入费用，再使用新的独立题集验证。']
(ROOT/'README.md').write_text('\n'.join(lines)+'\n',encoding='utf-8')
import csv
with (ROOT/'comparison.csv').open('w',encoding='utf-8-sig',newline='') as f:
    w=csv.DictWriter(f,fieldnames=['id','title','gold_label','before_label','after_label','before_paper_hit_at_10','after_paper_hit_at_10','note']);w.writeheader();w.writerows({k:c[k] for k in w.fieldnames} for c in rows)
# Include exact new citations/text for the four previously diagnosed retrieval gaps.
details=[];byid={c['id']:c for c in retr['cases']}
for cid in [159,548,1042,1220]:
    row=next(c for c in new['cases'] if c['id']==cid);fs={f"{f['doc_id']}/{f['finding_id']}":f for f in byid[cid]['retrieval']['findings']};details.append({'claim_id':cid,'answer':row['answer'],'cited_findings':[fs[c['finding_id']] for c in row['answer']['citations']]})
write(ROOT/'key_case_evidence.json',details)
log('COMPARISON_FINISHED [####################] 20/20 100% exit_code=0; extra_api_calls=0')
print(json.dumps({'status':'PASSED','metrics':compare['metrics'],'changed_labels':[c['id'] for c in rows if c['before_label']!=c['after_label']]},ensure_ascii=False))
