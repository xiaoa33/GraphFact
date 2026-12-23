import collections,csv,hashlib,itertools,json
from pathlib import Path

root=Path(__file__).resolve().parent;old=root/'results';out=root/'round2'
def readl(p):return [json.loads(l) for l in p.open(encoding='utf-8')]
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
s=json.loads((out/'summary.json').read_text(encoding='utf-8'));entities=readl(out/'entities.jsonl');original=readl(old/'entities.jsonl');by={e['entity_id']:e for e in entities};oldby={e['entity_id']:e for e in original}
with (out/'round1_to_round2_mapping.csv').open(encoding='utf-8-sig',newline='') as f:m={r['round1_entity_id']:r['round2_entity_id'] for r in csv.DictReader(f)}
assert len(m)==59007 and set(m)==set(oldby) and set(m.values())==set(by)
uids=[]
for e in entities:
    members=[oldby[i] for i in e['round1_entity_ids']]
    assert len({x['type'] for x in members})==1 and {x['type'] for x in members}=={e['type']}
    assert all(x['merge_scope']==e['merge_scope'] for x in members)
    assert {uid for x in members for uid in x['source_uids']}==set(e['source_uids'])
    assert e['source_count']==len(e['source_uids'])
    uids.extend(e['source_uids'])
assert len(uids)==len(set(uids))==71789
link_counts={}
for name in ['entity_mapping.csv','finding_entity_links.csv']:
    count=0
    with (old/name).open(encoding='utf-8-sig',newline='') as a,(out/name).open(encoding='utf-8-sig',newline='') as b:
        for x,y in itertools.zip_longest(csv.DictReader(a),csv.DictReader(b)):
            assert x is not None and y is not None
            new_id=m[x['global_entity_id']];x['global_entity_id']=new_id
            assert x==y and new_id in by
            count+=1
    link_counts[name]=count
assert link_counts=={'entity_mapping.csv':71789,'finding_entity_links.csv':168693}
pairs=readl(out/'candidate_pair_decisions.jsonl');groups=readl(out/'candidate_group_decisions.jsonl');pairby={frozenset([d['left_entity_id'],d['right_entity_id']]):d for d in pairs}
assert len(pairby)==len(pairs)==62764
for d in pairs:
    same=m[d['left_entity_id']]==m[d['right_entity_id']]
    assert same==(d['decision']=='MERGE')
    if d['initial_decision']=='KEEP':assert not same
    if d['reason']=='UNIQUE_SOURCE_PARENTHETICAL_ABBREVIATION' and same:assert not d['abbreviation_sources_missing_local_definition'] and d['source_evidence']
assert len(groups)==5080
assert dict(collections.Counter(g['classification'] for g in groups))==s['group_classification']
for g in groups:
    assert sorted({m[i] for i in g['entity_ids']})==g['new_entity_ids']
for name,h in s['input_sha256'].items():assert sha(old/name)==h
regressions={}
for a,b,expected in [('axon','axons','MERGE'),('serum','Sera','MERGE'),('Gluconeogenesis','gluconeogenesis','MERGE'),('survival','overall survival','KEEP')]:
    found=[d for d in pairs if {d['left_name'],d['right_name']}=={a,b}]
    assert found,(a,b,'regression example missing')
    assert any(d['decision']==expected for d in found),(a,b,'unexpected decision')
    regressions[a+' / '+b]=expected
validation={'status':'PASSED','api_calls':0,'original_entities_mapped':len(m),'raw_source_entities_preserved':len(uids),'candidate_pairs_checked':len(pairs),'candidate_groups_checked':len(groups),'new_entities':len(entities),'row_by_row_link_preservation':link_counts,'no_explicit_keep_pair_merged':True,'all_round1_hashes_unchanged':True,'regression_examples':regressions}
(out/'validation_report.json').write_text(json.dumps(validation,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')

reason_cn={
 'UNKNOWN_OR_INCOMPATIBLE_PROVENANCE_SCOPE':'物种缺失或来源范围不一致',
 'SOURCE_TYPE_DISAGREEMENT':'实体类型不一致，需核对原文',
 'UNSPECIFIED_ENTITY_TYPE':'OTHER类别尚未明确',
 'NO_SUFFICIENT_LOCAL_IDENTITY_EVIDENCE':'缺少足够同一性依据',
 'ABBREVIATION_SOURCE_CONTEXT_INSUFFICIENT':'短名自身来源缺少同文缩写定义',
 'CHEMICAL_FORMULATION_OR_SYMBOL_NEEDS_CONTEXT':'化学名称、符号或配方需上下文',
 'MOLECULAR_SYMBOL_NEEDS_CONTEXT':'基因蛋白等符号需上下文',
 'TAXON_OR_ENTITY_AMBIGUITY':'物种或实体含义存在歧义',
 'STUDY_POPULATIONS_REMAIN_SCOPED':'不同研究人群保留文档范围',
 'QUALIFIED_AND_GENERAL_NAMES_KEPT_SEPARATE':'保留名称中额外限定，不凭包含关系合并',
 'GENE_AND_PROTEIN_REMAIN_DISTINCT':'基因与蛋白保留区别',
 'EXPLICIT_DIFFERENT_TAXA':'明确不同物种',
 'CASE_ONLY_NONMOLECULAR_NAME':'普通非分子名称大小写差异',
 'CURATED_INFLECTION_OR_SPELLING':'固定词表中的单复数或拼写变体',
 'UNIQUE_SOURCE_PARENTHETICAL_ABBREVIATION':'短名同文定义且含义唯一',
}
group_reasons=collections.Counter();class_cn={'MERGED':'整组已合并','KEEP_SEPARATE':'按规则保留分开','REVIEW':'仍有待定关系'}
csv_rows=[]
for g in groups:
    ds=[pairby[frozenset([a,b])] for a,b in itertools.combinations(g['entity_ids'],2)]
    review_reasons=sorted({d['reason'] for d in ds if d['decision']=='REVIEW'})
    if g['classification']=='REVIEW':group_reasons.update(review_reasons)
    rs=review_reasons or sorted({d['reason'] for d in ds})
    csv_rows.append([g['candidate_group_id'],g['token'],class_cn[g['classification']],g['entity_count'],g['new_entity_count'],g['pair_decision_counts'].get('MERGE',0),g['pair_decision_counts'].get('KEEP',0),g['pair_decision_counts'].get('REVIEW',0),'；'.join(reason_cn.get(r,r) for r in rs),' / '.join(oldby[i]['canonical_name'] for i in g['entity_ids'][:10])])
headers=['候选组ID','匹配词','分级','原实体数','现实体数','已合并关系数','保留关系数','待定关系数','原因','名称预览（最多10项）']
for filename,label in [('候选分级.csv',None),('未确定事项.csv','仍有待定关系'),('保留分开.csv','按规则保留分开'),('已合并组.csv','整组已合并')]:
    with (out/filename).open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.writer(f);w.writerow(headers);w.writerows(row for row in csv_rows if label is None or row[2]==label)
examples=[c for c in readl(out/'merge_components.jsonl') if any('CASE_ONLY' not in rule for rule in c['merge_rules'])]
text=['# 第二轮：零API候选分级与本地合并','',f'API调用：0。首轮{len(original):,}条汇总实体，处理后{len(entities):,}条，减少{s["reduction"]:,}条重复；共有{s["merge_components"]:,}个合并簇。原始71,789条实体来源及168,693条发现连接全部保留。','', '## 分级结果','', '| 分级 | 候选组数量 |','|---|---:|']
for key in ['MERGED','KEEP_SEPARATE','REVIEW']:text.append(f'| {class_cn[key]} | {s["group_classification"][key]:,} |')
text+=['','一个候选组可能包含部分已合并、部分保留、部分待定关系。只要仍有待定关系，整组列为待定；因此“整组已合并432组”不等于全部合并簇数，也不等于减少的实体数。详细组合以candidate_pair_decisions.jsonl为准。','', '## 本轮实际做了什么','', '1. 对5,080组候选中的62,764对去重实体组合逐项判定。','2. 同类型、同来源范围下，合并普通非分子名称的大小写差异，例如Gluconeogenesis/ gluconeogenesis、Type 2 diabetes/type 2 diabetes。基因蛋白和化学符号不作统一大小写处理。','3. 用明确小词表处理单复数，如axon/axons、serum/Sera、nuclei/nucleus；没有泛化词干提取。','4. 在原始摘要中查找括号缩写定义，共找到1,166条定义记录。短名在其自身来源论文中未给出所需定义的跨论文匹配继续待定；本轮没有新增跨长短名合并。','5. 明确不同物种、基因与蛋白、不同研究人群及带有额外概念限定的名称按规则分开。KEEP表示本轮不合并的政策判断，不代表已证明所有名称在生物学上永远不相同。','6. 更新全部文档内实体到新全局ID的映射，以及发现引用连接；原始发现、标注、实体类型和物种字段均未改写。首轮文件哈希全部保持一致。','', '## 还有哪些没确定','', '| 待定原因 | 涉及候选组 |','|---|---:|']
for reason,n in group_reasons.most_common():text.append(f'| {reason_cn.get(reason,reason)} | {n:,} |')
text+=['','原因可能重叠，不能相加当作总组数。这些是待定的实体同一性关系，不是待修复论文数量，也不要求全部交给API。','', '主要剩余问题是：p53、IL-6等的物种和基因/蛋白含义；OTHER条目具体属于什么；文内别名是否能全库通用；短名缺少同文定义；以及测量指标的范围、单位或结局限定是否一致。保持分开不妨碍先构图，后续可以根据实际检索需要逐组核对。','', '## 查看文件','', '- 先看：候选分级.csv、未确定事项.csv、保留分开.csv、已合并组.csv。','- 当前实体表：entities.csv / entities.jsonl。','- 全量来源映射：entity_mapping.csv；首轮到本轮映射：round1_to_round2_mapping.csv。','- 发现连接：finding_entity_links.csv。','- 逐对判定理由与原文定义出处：candidate_pair_decisions.jsonl。','- 完整性验证：validation_report.json；处理规则：rules.json。','', '实体的aliases仍是来源标注汇总，不是全局认证同义词。后续不应直接把全部aliases生成SAME_AS边。']
(out/'本轮处理报告.md').write_text('\n'.join(text)+'\n',encoding='utf-8')
(out/'unresolved_reason_summary.json').write_text(json.dumps({'groups_with_review':s['group_classification']['REVIEW'],'reason_group_counts':dict(group_reasons),'overlapping_reasons':True},ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps(validation,ensure_ascii=False));print('UNRESOLVED_GROUP_REASONS',json.dumps(group_reasons,ensure_ascii=False))
