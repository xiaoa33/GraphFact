"""Fresh20 development-set claims, fixed v3 retrieval, no LLM/API calls.

Gold is used for eligibility/sample exclusion and post-freeze scoring only.
No gold field is passed to the retrieval function. No failed case is replaced.
"""
import collections,csv,datetime,hashlib,json,random,shutil,sqlite3,sys,threading,time
from pathlib import Path
ROOT=Path(__file__).resolve().parent;BASE=ROOT.parent;SEED=2026122301
sys.path.insert(0,str(BASE/'retrieval_v3'))
import retrieval_v3 as engine
from answer_protocol_v3 import validate_answer
engine.v2.ROOT=ROOT # logging only; retrieval code/indices/rules remain unchanged
START=time.monotonic();STATE={'phase':'INITIALIZING','done':0};LOCK=threading.Lock()
def sha(p):
    h=hashlib.sha256()
    with p.open('rb') as f:
        for chunk in iter(lambda:f.read(1024*1024),b''):h.update(chunk)
    return h.hexdigest()
def write(p,x):
    tmp=p.with_suffix(p.suffix+'.tmp');tmp.write_text(json.dumps(x,ensure_ascii=False,indent=2)+'\n',encoding='utf-8');tmp.replace(p)
def log(event,**fields):
    with LOCK:
        n=STATE['done'];line=datetime.datetime.now().astimezone().isoformat(timespec='seconds')+f' {event} [{"#"*n}{"."*(20-n)}] {n}/20 {n*5}% '+json.dumps({'phase':STATE['phase'],**fields},ensure_ascii=False)
        with (ROOT/'progress.log').open('a',encoding='utf-8') as f:f.write(line+'\n')
def normalized_claim(text):return ' '.join(text.lower().split())
def select():
    dest=ROOT/'sample_20.json'
    if dest.exists():return json.loads(dest.read_text(encoding='utf-8'))
    dev=[json.loads(line) for line in (BASE.parent/'raw_data/data/claims_dev.jsonl').read_text(encoding='utf-8').splitlines()]
    old=json.loads((BASE/'validation_20/sample_20.json').read_text(encoding='utf-8'));audit=[json.loads(line) for line in (BASE/'annotation/runs/20261219_204942_gpt61sol_v1/audit_claims_50.jsonl').read_text(encoding='utf-8').splitlines()]
    used_claims=old+audit;used_ids={c['id'] for c in used_claims};used_text={normalized_claim(c['claim']) for c in used_claims};used_papers={int(doc) for c in used_claims for doc in c['evidence']}
    eligible=[c for c in dev if c['evidence'] and c['id'] not in used_ids and normalized_claim(c['claim']) not in used_text and not set(map(int,c['evidence']))&used_papers]
    shuffled=sorted(eligible,key=lambda c:c['id']);random.Random(SEED).shuffle(shuffled);sample=[];newpapers=set();newtext=set()
    for c in shuffled:
        docs=set(map(int,c['evidence']));text=normalized_claim(c['claim'])
        if docs&newpapers or text in newtext:continue
        sample.append(c);newpapers.update(docs);newtext.add(text)
        if len(sample)==20:break
    assert len(sample)==20;sample.sort(key=lambda c:c['id'])
    assert not {c['id'] for c in sample}&used_ids;assert not {int(d) for c in sample for d in c['evidence']}&used_papers
    write(dest,sample);write(ROOT/'queries.json',[{'id':c['id'],'claim':c['claim']} for c in sample])
    write(ROOT/'sampling_manifest.json',{'source':'raw_data/data/claims_dev.jsonl','seed':SEED,'eligible_count':len(eligible),'sample_count':20,'require_nonempty_standard_evidence':True,'excluded_prior_claims':len(used_claims),'excluded_prior_standard_papers':len(used_papers),'prior_claim_sources':['validation_20/sample_20.json','annotation/runs/20261219_204942_gpt61sol_v1/audit_claims_50.jsonl'],'excluded_shared_prior_standard_papers':True,'no_shared_standard_papers_within_new_batch':True,'claim_ids':[c['id'] for c in sample],'standard_papers':sorted(newpapers),'selection_frozen_before_retrieval':True,'replace_failed_cases':False})
    return sample
def freeze_sources():
    files=[BASE/'retrieval_v3/retrieval_v3.py',BASE/'retrieval_v2/retrieval_v2.py',BASE/'retrieval_v3/answer_protocol_v3.py',BASE/'retrieval_v2/search.sqlite',BASE/'retrieval_v3/sentence_index.sqlite']
    hashes={str(p.relative_to(BASE)):sha(p) for p in files}
    write(ROOT/'frozen_sources.json',{'created':datetime.datetime.now().astimezone().isoformat(),'sha256':hashes,'window_radius':engine.WINDOW,'character_budget':engine.CHAR_BUDGET,'retrieval_rules_changed':False})
    (ROOT/'source_snapshots').mkdir(exist_ok=True)
    for p in files:
        if p.suffix=='.py':shutil.copy2(p,ROOT/'source_snapshots'/p.name)
    return hashes
def verify_result(result,paths,edge_roles,graph,original_nodes):
    ctx=result['context'];assert result['gold_used_in_retrieval'] is False and result['retrieval_inputs']==['claim text'];assert len(engine.compact(ctx))<=48000
    def no_gold(obj):
        if isinstance(obj,dict):
            assert not set(obj)&{'gold_label','gold_evidence','review_status','review_note','truth_prediction'}
            for x in obj.values():no_gold(x)
        elif isinstance(obj,list):
            for x in obj:no_gold(x)
    no_gold(result)
    for key,s in result['candidate_sentences'].items():
        assert key==f"{s['doc_id']}:{s['sentence_id']}";assert (f"scifact_v1_2dad77882e:P:{s['doc_id']}",s['node_id']) in paths
        if s['node_id'] not in original_nodes:original_nodes[s['node_id']]=json.loads(graph.execute('SELECT props_json FROM nodes WHERE id=?',(s['node_id'],)).fetchone()[0])
        assert original_nodes[s['node_id']]['text']==s['text']
        for fid,roles in s['finding_links'].items():assert set(edge_roles[('scifact_v1_2dad77882e:F:'+fid.replace('/',':'),s['node_id'])])==set(roles)
    for key,s in ctx['sentences'].items():
        assert s['text']==result['candidate_sentences'][key]['text']
        probe={'label':'NOINFO','explanation_zh':'引用路径测试，非模型答案','citations':[{'kind':'sentence','doc_id':s['doc_id'],'sentence_ids':[s['sentence_id']],'reason_zh':'真实论文原句路径'}],'limitations_zh':['仅测试结构']};validate_answer(probe,ctx)
        for fid in s['finding_links']:assert fid in ctx['findings'] and key in ctx['findings'][fid]['evidence_keys']
def main():
    for directory in ('contexts','results'):(ROOT/directory).mkdir(exist_ok=True)
    log('STARTED',model_api_calls=0);sample=select();STATE['phase']='freeze unchanged v3 sources and indices';hashes=freeze_sources();log('SOURCES_FROZEN',seed=SEED,claims=20)
    queries=json.loads((ROOT/'queries.json').read_text(encoding='utf-8'));results=[]
    STATE['phase']='blind retrieval; query text only'
    with engine.v2.connect() as driver:
        with driver.session(database='neo4j') as session:
            for i,q in enumerate(queries,1):
                began=time.monotonic()
                try:result=engine.retrieve_context(session,q['claim']);item={'id':q['id'],'claim':q['claim'],'status':'SUCCESS','retrieval':result};write(ROOT/'contexts'/f"{q['id']}.json",result['context'])
                except Exception as e:item={'id':q['id'],'claim':q['claim'],'status':'FAILED','error':type(e).__name__+': '+str(e)}
                write(ROOT/'results'/f"{q['id']}.json",item);results.append(item);STATE['done']=i;log('PROGRESS',claim_id=q['id'],status=item['status'],seconds=round(time.monotonic()-began,3))
    write(ROOT/'blind_retrieval_20.json',{'status':'FROZEN','queries':results,'model_api_calls':0,'note':'Complete batch frozen before gold scoring; failed claims retained, never replaced.'})
    STATE['phase']='post-freeze coverage and provenance validation';log('SCORING_STARTED')
    graphpath=BASE/'kg_ready/bundle/graph.sqlite';graph=sqlite3.connect('file:'+graphpath.as_posix()+'?mode=ro',uri=True);paths=set();edge_roles={};original_nodes={}
    for a,b,t,p in graph.execute("SELECT source,target,type,props_json FROM edges WHERE type IN ('HAS_SENTENCE','EVIDENCED_BY')"):
        if t=='HAS_SENTENCE':paths.add((a,b))
        else:edge_roles[(a,b)]=json.loads(json.loads(p)['roles_json'])
    gold={c['id']:c for c in sample};rows=[];summary=collections.Counter()
    for item in results:
        cid=item['id'];g=gold[cid];pairs={f'{doc}:{sid}' for doc,es in g['evidence'].items() for e in es for sid in e['sentences']};gd=set(map(int,g['evidence']));result=item.get('retrieval');papers=[];candidate=set();final=set()
        if result:
            verify_result(result,paths,edge_roles,graph,original_nodes);papers=[p['doc_id'] for p in result['ranked_papers']];candidate=set(result['candidate_sentences']);final=set(result['context']['sentences'])
        missing=[]
        for key in sorted(pairs-final):
            doc,sid=map(int,key.split(':'));node='scifact_v1_2dad77882e:S:'+key;exists=graph.execute('SELECT props_json FROM nodes WHERE id=?',(node,)).fetchone();text=json.loads(exists[0])['text'] if exists else None
            reason='RETRIEVAL_FAILED' if result is None else 'PAPER_NOT_IN_TOP10' if doc not in papers else 'SENTENCE_NOT_IN_CANDIDATES' if key not in candidate else 'PACKING_BUDGET'
            missing.append({'sentence_key':key,'doc_id':doc,'sentence_id':sid,'exists_in_original_graph':bool(exists),'reason':reason,'text':text})
        labels=sorted({e['label'] for es in g['evidence'].values() for e in es});row={'id':cid,'claim':g['claim'],'source':'claims_dev.jsonl','gold_labels':labels,'retrieval_status':item['status'],'gold_sentence_count':len(pairs),'paper_hit_at_1':bool(gd&set(papers[:1])),'paper_hit_at_5':bool(gd&set(papers[:5])),'paper_hit_at_10':bool(gd&set(papers[:10])),'candidate_any':bool(pairs&candidate),'candidate_complete':pairs<=candidate,'candidate_gold_sentence_hits':len(pairs&candidate),'final_any':bool(pairs&final),'final_complete':pairs<=final,'final_gold_sentence_hits':len(pairs&final),'candidate_missing_keys':sorted(pairs-candidate),'final_missing_keys':sorted(pairs-final),'final_characters':result['packing']['characters'] if result else 0,'ranked_papers':result['ranked_papers'] if result else [],'miss_diagnosis':missing}
        rows.append(row)
        for k in ('gold_sentence_count','paper_hit_at_1','paper_hit_at_5','paper_hit_at_10','candidate_any','candidate_complete','candidate_gold_sentence_hits','final_any','final_complete','final_gold_sentence_hits'):summary[k]+=row[k]
    graph.close()
    for path,expected in hashes.items():assert sha(BASE/path)==expected,'Frozen dependency changed during evaluation: '+path
    summary.update({'claims':20,'retrieval_failures':sum(r['retrieval_status']!='SUCCESS' for r in rows),'model_api_calls':0,'final_any_rate':sum(r['final_any'] for r in rows)/20,'final_complete_rate':sum(r['final_complete'] for r in rows)/20,'final_sentence_recall':sum(r['final_gold_sentence_hits'] for r in rows)/sum(r['gold_sentence_count'] for r in rows),'elapsed_seconds':round(time.monotonic()-START,2)})
    report={'status':'COMPLETED','version':'v3 unchanged','source':'claims_dev.jsonl','sample_seed':SEED,'summary':dict(summary),'cases':rows,'sampling_manifest':'sampling_manifest.json','frozen_sources':'frozen_sources.json','independence':'New claims and standard papers are disjoint from prior20 and earlier50 claim audits; no shared standard paper within this batch. Entire corpus is already present in KG by design.','limitations':['One small random sample of20 eligible development claims; uncertainty remains.','Labels/evidence were used for eligibility and exclusions, then scoring only; retrieval inputs were text only.','Standard sentence coverage is not semantic entailment or model-answer accuracy.','No rule tuning, prompt change, failed-case replacement or paid model calls in this evaluation.']};write(ROOT/'report.json',report)
    with (ROOT/'coverage.csv').open('w',encoding='utf-8-sig',newline='') as f:
        keys=['id','claim','gold_sentence_count','paper_hit_at_10','candidate_gold_sentence_hits','final_gold_sentence_hits','candidate_complete','final_complete','final_missing_keys'];w=csv.DictWriter(f,fieldnames=keys);w.writeheader();w.writerows({k:r[k] for k in keys} for r in rows)
    checks={'status':'PASSED','sample_size':20,'v3_code_and_indices_unchanged':True,'old_claims_and_standard_papers_excluded':True,'new_batch_standard_papers_disjoint':True,'retrieval_frozen_before_scoring':True,'candidate_and_final_sentence_provenance_checked':True,'unique_original_sentences_checked':len(original_nodes),'final_sentence_citations_checked':True,'no_gold_fields_in_context':True,'within_48000_character_budget':True,'failed_cases_retained':True,'model_api_calls':0};write(ROOT/'checks.json',checks)
    s=summary;lines=['# 新20条命题：冻结v3的检索覆盖验证','','开发集抽20条都有标准证据的命题；排除旧20题及早先50题核查用过的标准论文，新批次内部也不共用标准论文。随机种子2026122301，未按结果换题。v3代码、索引、48,000字符预算与±2句规则均保持不变。','', '## 结果','','| 指标 | 新20题 |','|---|---:|',f"| 标准论文命中@1 | {s['paper_hit_at_1']}/20 |",f"| 标准论文命中@5 | {s['paper_hit_at_5']}/20 |",f"| 标准论文命中@10 | {s['paper_hit_at_10']}/20 |",f"| 候选证据至少命中一条标准句 | {s['candidate_any']}/20 |",f"| 候选证据找齐全部标准句 | {s['candidate_complete']}/20 |",f"| 最终上下文至少命中一条标准句 | {s['final_any']}/20 |",f"| 最终上下文找齐全部标准句 | {s['final_complete']}/20 |",f"| 最终标准句覆盖 | {s['final_gold_sentence_hits']}/{s['gold_sentence_count']} |",f"| 模型API调用 | 0 |",'', '## 逐题','','| 题号 | 命题 | 标准句数 | 候选命中 | 最终命中 | 最终全部覆盖 |','|---|---|---:|---:|---:|---|']
    for r in rows:lines.append(f"| {r['id']} | {r['claim']} | {r['gold_sentence_count']} | {r['candidate_gold_sentence_hits']} | {r['final_gold_sentence_hits']} | {'是' if r['final_complete'] else '否'} |")
    lines+=['','## 未覆盖情况','']
    misses=[r for r in rows if r['miss_diagnosis']]
    if not misses:lines+=['这批样本未发现标准句遗漏；不能据此认定所有新命题都能100%覆盖。']
    for r in misses:
        lines += [f"### 命题{r['id']}",r['claim'],'']
        for m in r['miss_diagnosis']:lines += [f"- {m['sentence_key']}：{m['reason']}；原图存在：{m['exists_in_original_graph']}。原句：{m['text']}"]
    lines+=['','只把命题文本传给检索；先完成并冻结整批检索，再对照金标准评分。仅检索覆盖，不运行模型回答。图谱已包含全体语料，因此“新批次”指未参与调试的新命题及新标准论文，并非图谱之外的新文献。','','文件：sample_20.json为固定样本；queries.json仅id与文本；blind_retrieval_20.json为评分前冻结结果；contexts/为最终上下文；report.json与coverage.csv为评分；checks.json为检查；source_snapshots/与frozen_sources.json用于复核未修改算法。']
    (ROOT/'README.md').write_text('\n'.join(lines)+'\n',encoding='utf-8');STATE['phase']='COMPLETED';log('FINISHED',exit_code=0,summary=dict(summary));print(json.dumps(dict(summary),ensure_ascii=False))
if __name__=='__main__':
    ROOT.mkdir(exist_ok=True);done=threading.Event()
    def heartbeat():
        while not done.wait(45):log('HEARTBEAT',elapsed_seconds=round(time.monotonic()-START,2),model_api_calls=0)
    threading.Thread(target=heartbeat,daemon=True).start()
    try:main()
    except BaseException as e:STATE['phase']='FAILED';log('FAILED',exit_code=1,error=str(e));raise
    finally:done.set()
