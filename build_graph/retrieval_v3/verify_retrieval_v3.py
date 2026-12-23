"""Gold used only AFTER retrieval freezing. All validation is local, no LLM."""
import collections,csv,datetime,hashlib,json,pathlib,sqlite3,sys
ROOT=pathlib.Path(__file__).resolve().parent;BASE=ROOT.parent
from retrieval_v3 import compact,stripped,CHAR_BUDGET,log
from answer_protocol_v3 import validate_answer,SYSTEM
def write(p,x):p.write_text(json.dumps(x,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
log('STARTED','zero-API provenance, protocol and coverage verification')
frozen=ROOT/'blind_retrieval_20.json';data=json.loads(frozen.read_text(encoding='utf-8'));assert data['status']=='FROZEN' and len(data['queries'])==20
baseline=json.loads((BASE/'retrieval_v2/retrieval_report.json').read_text(encoding='utf-8'));gold={c['id']:c for c in baseline['cases']};source=BASE/'kg_ready/bundle/graph.sqlite';db=sqlite3.connect('file:'+source.as_posix()+'?mode=ro',uri=True)
paths=set();evidence={};citation_tests=[];checked_nodes={};summary=collections.Counter();rows=[];characters_before=0;characters_after=0
for a,b,t,p in db.execute("SELECT source,target,type,props_json FROM edges WHERE type IN ('HAS_SENTENCE','EVIDENCED_BY')"):
    if t=='HAS_SENTENCE':paths.add((a,b))
    else:evidence[(a,b)]=json.loads(json.loads(p)['roles_json'])
def bad_fixture(name,answer,ctx):
    try:validate_answer(answer,ctx)
    except ValueError as e:citation_tests.append({'test':name,'expected':'REJECT','actual':'REJECT','reason':str(e)});return
    raise AssertionError('Invalid citation accepted: '+name)
def fixture(cite):return {'label':'NOINFO','explanation_zh':'协议结构测试，不是模型预测。','citations':[cite],'limitations_zh':['仅测试引用结构与路径，不判断命题。']}
assert stripped({'false':False,'zero':0,'empty':[],'null':None},{})=={'false':False,'zero':0}
for i,c in enumerate(data['queries'],1):
    cid=c['id'];r=c['retrieval'];ctx=r['context'];assert r['gold_used_in_retrieval'] is False and r['retrieval_inputs']==['claim text'];assert ctx['claim']==gold[cid]['claim'];assert len(compact(ctx))<=CHAR_BUDGET
    def no_gold(v):
        if isinstance(v,dict):
            assert not set(v)&{'gold_label','gold_evidence','review_status','review_note','truth_prediction'}
            for x in v.values():no_gold(x)
        elif isinstance(v,list):
            for x in v:no_gold(x)
    no_gold(ctx);no_gold(r)
    for key,s in r['candidate_sentences'].items():
        assert key==f"{s['doc_id']}:{s['sentence_id']}";assert (f"scifact_v1_2dad77882e:P:{s['doc_id']}",s['node_id']) in paths
        if s['node_id'] not in checked_nodes:checked_nodes[s['node_id']]=json.loads(db.execute('SELECT props_json FROM nodes WHERE id=?',(s['node_id'],)).fetchone()[0])
        assert checked_nodes[s['node_id']]['text']==s['text']
        for fid,roles in s['finding_links'].items():
            fnode='scifact_v1_2dad77882e:F:'+fid.replace('/',':');assert (fnode,s['node_id']) in evidence;assert set(roles)==set(evidence[(fnode,s['node_id'])])
    for key,s in ctx['sentences'].items():
        assert s['text']==r['candidate_sentences'][key]['text'];assert s['paper_path_verified'] is True
        for fid in s['finding_links']:assert fid in ctx['findings'] and key in ctx['findings'][fid]['evidence_keys']
    for fid,f in ctx['findings'].items():
        assert f['condition_ref'] in ctx['conditions'] and f['comparison_ref'] in ctx['comparisons'];assert all(e in ctx['entities'] for e in f['entity_ids'])
        for key in f['evidence_keys']:assert key in ctx['sentences'] and fid in ctx['sentences'][key]['finding_links']
    first=next(iter(ctx['sentences'].values()));independent={'kind':'sentence','doc_id':first['doc_id'],'sentence_ids':[first['sentence_id']],'reason_zh':'结构测试'};validate_answer(fixture(independent),ctx);citation_tests.append({'test':f'{cid}:standalone','expected':'ACCEPT','actual':'ACCEPT'})
    fid=next((fid for fid,f in ctx['findings'].items() if f['evidence_keys']),None)
    if fid:
        f=ctx['findings'][fid];s=ctx['sentences'][f['evidence_keys'][0]];ref={'kind':'finding','finding_id':fid,'doc_id':s['doc_id'],'sentence_ids':[s['sentence_id']],'reason_zh':'结构测试'};validate_answer(fixture(ref),ctx)
        citation_tests.append({'test':f'{cid}:finding','expected':'ACCEPT','actual':'ACCEPT'})
        legacy=dict(ref);del legacy['kind'];validate_answer(fixture(legacy),ctx)
        unlinked=next((s for s in ctx['sentences'].values() if s['doc_id']==f['doc_id'] and fid not in s['finding_links']),None)
        if unlinked:bad_fixture(f'{cid}:fabricated_finding_edge',fixture({**ref,'sentence_ids':[unlinked['sentence_id']]}),ctx)
    bad_fixture(f'{cid}:absent_sentence',fixture({**independent,'sentence_ids':[99999999]}),ctx)
    bad_fixture(f'{cid}:forged_paper',fixture({**independent,'doc_id':99999999}),ctx)
    bad_fixture(f'{cid}:bool_as_sentence_id',fixture({**independent,'sentence_ids':[True]}),ctx)
    bad_fixture(f'{cid}:sentence_with_fake_finding',fixture({**independent,'finding_id':'fake/f1'}),ctx)
    bad_fixture(f'{cid}:decisive_without_citation',{'label':'SUPPORT','explanation_zh':'结构测试','citations':[],'limitations_zh':[]},ctx)
    g=gold[cid]['gold_evidence'];pairs={f'{doc}:{sid}' for doc,es in g.items() for e in es for sid in e['sentences']};cand=set(r['candidate_sentences']);final=set(ctx['sentences']);before={f"{e['doc_id']}:{e['sentence_id']}" for f in gold[cid]['retrieval']['findings'] for e in f['evidence']}
    row={'id':cid,'claim':c['claim'],'has_gold':bool(g),'gold_sentence_count':len(pairs),'v2_hit_count':len(pairs&before),'candidate_hit_count':len(pairs&cand),'final_hit_count':len(pairs&final),'v2_complete':pairs<=before if g else None,'candidate_complete':pairs<=cand if g else None,'final_complete':pairs<=final if g else None,'candidate_any':bool(pairs&cand) if g else None,'final_any':bool(pairs&final) if g else None,'newly_covered':sorted((pairs&final)-before),'lost_from_v2':sorted((pairs&before)-final),'missing_final':sorted(pairs-final),'characters_before':len(json.loads((BASE/'deepseek_20_v2/requests'/f'{cid}.json').read_text(encoding='utf-8'))['messages'][1]['content']),'characters_after':len(compact(ctx)),'candidate_sentences':len(cand),'final_sentences':len(final),'finding_descriptions':len(ctx['findings'])}
    rows.append(row);characters_before+=row['characters_before'];characters_after+=row['characters_after']
    if g:
        summary['evidence_claims']+=1
        for k in ('gold_sentence_count','v2_hit_count','candidate_hit_count','final_hit_count','v2_complete','candidate_complete','final_complete','candidate_any','final_any'):summary[k]+=row[k]
    # These are prepared request files only. This script has NO transport code.
    (ROOT/'model_inputs').mkdir(exist_ok=True)
    write(ROOT/'model_inputs'/f'{cid}.json',{'model':'deepseek-flash','messages':[{'role':'system','content':SYSTEM},{'role':'user','content':compact(ctx)}],'thinking':{'type':'disabled'},'max_tokens':1600,'response_format':{'type':'json_object'}})
    log('PROGRESS','provenance, citation fixtures and post-freeze scoring',i,20)
db.close();summary.update({'claims':20,'noinfo_claims':20-summary['evidence_claims'],'characters_before_total':characters_before,'characters_after_total':characters_after,'character_reduction_percent':round((1-characters_after/characters_before)*100,2),'model_api_calls':0})
report={'status':'COMPLETED','scope':'Local retrieval/packing/citation-protocol validation ONLY. No new model answer or entailment accuracy measured.','version':'3.0','summary':dict(summary),'cases':rows,'limitations':['Same20 previously inspected training cases: development regression, not held-out generalization.','A retrieved/context sentence need not entail the claim; coverage and citation validity do not measure truth accuracy.','48k-character budget refers to compact serialized context, not tokens, pretty JSON size or total API cost.','Neighbor candidates retain contextual roles; no new Finding-EVIDENCED_BY edges are fabricated.'],'frozen_retrieval_sha256':sha(frozen),'gold_only_used_after_retrieval_freeze':True};write(ROOT/'report.json',report)
write(ROOT/'checks.json',{'status':'PASSED','questions':20,'unique_original_sentences_checked':len(checked_nodes),'actual_paper_sentence_paths_checked':True,'actual_finding_evidence_paths_checked':True,'no_gold_fields_in_context':True,'within_character_budget':True,'citation_test_count':len(citation_tests),'citation_tests':citation_tests,'false_and_zero_conditions_preserved':True,'model_api_calls':0})
with (ROOT/'comparison.csv').open('w',encoding='utf-8-sig',newline='') as f:
    names=['id','claim','gold_sentence_count','v2_hit_count','candidate_hit_count','final_hit_count','v2_complete','candidate_complete','final_complete','characters_before','characters_after','newly_covered','lost_from_v2','missing_final'];w=csv.DictWriter(f,fieldnames=names);w.writeheader();w.writerows({k:row[k] for k in names} for row in rows)
lines=['# 原句补全v3：零API离线验证','','只改检索、上下文打包和引用协议，没有重新调用DeepSeek，没有生成新的模型答案。原v1/v2结果与图谱实体、关系保持不变。','','## 覆盖率对比','','| 指标 | v2 | v3候选证据 | v3最终模型上下文 |','|---|---:|---:|---:|',f"| 至少命中一条标准证据的题目 | 16/16 | {summary['candidate_any']}/16 | {summary['final_any']}/16 |",f"| 全部标准句覆盖的题目 | {summary['v2_complete']}/16 | {summary['candidate_complete']}/16 | {summary['final_complete']}/16 |",f"| 标准句数量 | {summary['v2_hit_count']}/31 | {summary['candidate_hit_count']}/31 | {summary['final_hit_count']}/31 |",'',f"最终上下文总字符数：{characters_before:,} → {characters_after:,}，下降{summary['character_reduction_percent']}%。每题最多48,000个紧凑JSON Unicode字符；不是token数，也没有发生API扣费。",'', '## 实现','','1. 继续使用v2前10论文和最多50个来源发现；新增全库45,952句的本地全文索引，在候选论文内直接搜索原句。','2. 合并发现证据句、每篇前4个直接原句种子及其前后2句；邻近句标记为上下文，不自动视为支持。','3. 先给原句75%字符预算，再加入每篇最多2条发现描述及共享条件，最后用余量补证据块；预算裁剪不截断句子，种子和邻句作为完整块加入。','4. 共享相同实验条件/比较对象，删除空字段但保留False、0、不同剂量与条件；实体身份不因描述去重而合并。','5. Finding引用核对实际EVIDENCED_BY；独立句引用核对实际Paper-HAS_SENTENCE。只有真实路径且在最终上下文中的句子可引用。邻句不会被强行挂到某个发现。','','## 逐题对照','','| 题号 | 标准句数 | v2命中 | v3候选命中 | v3最终命中 | 新补回句（论文:0基句号） |','|---|---:|---:|---:|---:|---|']
for r in rows:lines.append(f"| {r['id']} | {r['gold_sentence_count']} | {r['v2_hit_count']} | {r['candidate_hit_count']} | {r['final_hit_count']} | {', '.join(r['newly_covered']) or '—'} |")
lines+=['','4条NOINFO无标准证据，标准句覆盖分母不包含它们；不能从此断言它们没有可用证据。','','## 文件','','- retrieval_v3.py：索引、双通道候选、邻句与字符预算。运行python retrieval_v3.py；只访问本地图。','- blind_retrieval_20.json：先冻结的候选与最终上下文，无标准答案字段。','- contexts/：实际可送入模型的20份上下文。','- answer_protocol_v3.py：双类型引用校验CLI及模型指令，不包含API调用。','- model_inputs/：准备好的20份DeepSeek请求体，无密钥、未发送。','- verify_retrieval_v3.py：原图路径、未改写原句、引用正反例、后评分与对比报告。','- checks.json：引用校验测试与原图一致性结果。','- report.json、comparison.csv：完整对照。','- progress.log：各阶段进度。','- failed_metadata_first/：首次本地检查暴露“元数据挤占证据预算”的失败版本；之后改为原句优先，未使用金标准来修改具体题目的检索。','','## 使用边界','','当前20题已经参与方法讨论和开发，不能把本轮覆盖率当成新题的预期成功率。零API校验只验证检索覆盖与引用结构；模型仍可能读错证据。新引用格式与旧版不同，未来调用模型时需使用本目录的提示词与校验器。']
(ROOT/'README.md').write_text('\n'.join(lines)+'\n',encoding='utf-8');log('FINISHED','zero-API verification',20,20,summary=dict(summary));print(json.dumps(dict(summary),ensure_ascii=False))
