"""Same20 claims/model/system prompt/settings; improved frozen graph retrieval."""
import collections,concurrent.futures,datetime,hashlib,json,sys,threading,time,urllib.request,urllib.error
from pathlib import Path
ROOT=Path(__file__).resolve().parent;BASE=ROOT.parent
sys.path[:0]=[str(BASE/'deepseek_20'),str(BASE/'neo4j_local')]
import deepseek_graph_qa as old
from setup_local_neo4j import protect
MODEL=old.MODEL;SYSTEM=old.SYSTEM;URL=old.ENDPOINT;START=time.monotonic();LOCK=threading.Lock();STATE={'done':0,'phase':'INITIALIZING'}
def write(p,v):
    tmp=p.with_suffix(p.suffix+'.tmp');tmp.write_text(json.dumps(v,ensure_ascii=False,indent=2)+'\n',encoding='utf-8');tmp.replace(p)
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def log(event,**kw):
    with LOCK:
        n=STATE['done'];bar='#'*n+'.'*(20-n)
        with (ROOT/'progress.log').open('a',encoding='utf-8') as f:f.write(datetime.datetime.now().astimezone().isoformat(timespec='seconds')+f' {event} [{bar}] {n}/20 {n*5}% '+json.dumps({'phase':STATE['phase'],**kw},ensure_ascii=False)+'\n')
def group(g):return {'text':g.get('text'),'combination':g.get('combination'),'states':[{'operation':m.get('operation'),'aspect':m.get('aspect'),'state_text':m.get('state_text')} for m in g.get('members',[]) if m.get('operation') or m.get('state_text')]}
def packet(c):
    ctx=old.packet(c);fs={str(f['doc_id'])+'/'+f['finding_id']:f for f in c['retrieval']['findings']}
    for row in ctx['findings']:
        f=fs[row['finding_id']];r=f['structured_context'];comparison=r.get('comparison') or {}
        # Keep study qualifications explicit without duplicating the full raw JSON.
        comp={k:v for k,v in comparison.items() if k not in ('entity_id','entity_ids','reference_entity_ids')}
        row.update(origin=f['origin'],evidence_basis=f['evidence_basis'],subject=group(r.get('subject') or {}),object=group(r.get('object') or {}),comparison=comp,transitions=f['transitions'])
    ctx['retrieval_note']='Top10 papers and at most50 Findings, using local BM25, exact reported entity forms, whole scientific identifiers, and paper-level Finding expansion; all evidence/entity/transition links read from Neo4j. No gold labels or doc filters. origin/evidence_basis distinguish prior work and interpretation from current experimental results.'
    return ctx
def validate(a,ctx):return old.validate(a,ctx)
def request(c,secret):
    ctx=packet(c);cid=c['id'];body={'model':MODEL,'messages':[{'role':'system','content':SYSTEM},{'role':'user','content':json.dumps(ctx,ensure_ascii=False,separators=(',',':'))}],'thinking':{'type':'disabled'},'max_tokens':1600,'response_format':{'type':'json_object'}}
    payload=json.dumps(body,ensure_ascii=False).encode();digest=hashlib.sha256(payload).hexdigest();path=ROOT/'answers'/f'{cid}.json'
    if path.exists():
        cached=json.loads(path.read_text(encoding='utf-8'));assert cached['request_sha256']==digest;validate(cached['answer'],ctx);return cached,True
    write(ROOT/'requests'/f'{cid}.json',body)
    for attempt in range(1,3):
        at=time.monotonic();log('API_REQUEST',claim_id=cid,attempt=attempt)
        record={'claim_id':cid,'attempt':attempt,'started':datetime.datetime.now().astimezone().isoformat()};recordpath=ROOT/'attempts'/f'{cid}_{attempt}.json';write(recordpath,record)
        try:
            req=urllib.request.Request(URL,data=payload,headers={'Authorization':'Bearer '+secret,'Content-Type':'application/json'})
            with urllib.request.urlopen(req,timeout=180) as response:data=json.loads(response.read().decode())
            write(ROOT/'responses'/f'{cid}_attempt{attempt}.json',data);record['http_response_received']=True;record['usage']=data.get('usage',{})
            assert data['choices'][0]['finish_reason']=='stop','Response truncated'
            a=json.loads(data['choices'][0]['message']['content']);validate(a,ctx)
            answer={'id':cid,'claim':c['claim'],'answer':a,'model_requested':MODEL,'model_returned':data.get('model'),'thinking':'disabled','request_sha256':digest,'attempt':attempt,'elapsed_seconds':round(time.monotonic()-at,3),'usage':data.get('usage',{}),'citation_validation':'PASSED','input_findings':len(ctx['findings']),'input_sentences':len(ctx['sentences']),'input_entities':len(ctx['entities']),'gold_in_request':False}
            write(path,answer);record['status']='SUCCESS';write(recordpath,record);return answer,False
        except urllib.error.HTTPError as e:
            message=e.read().decode(errors='replace').replace(secret,'[REDACTED]');record.update(status='HTTP_ERROR',http_status=e.code,error=message[:2000]);write(recordpath,record)
            if e.code in (400,401,402,403,404,422):raise RuntimeError(f'Official API rejected HTTP{e.code}: '+message[:250]) from None
            if attempt==2:raise
            log('RETRY',claim_id=cid,attempt=attempt,error=f'HTTP{e.code}')
        except Exception as e:
            record.update(status='FAILED',error=(type(e).__name__+': '+str(e)).replace(secret,'[REDACTED]'));write(recordpath,record)
            if attempt==2:raise
            log('RETRY',claim_id=cid,attempt=attempt,error=record['error'])
        time.sleep(2)
def finish(cases,answers):
    baseline=json.loads((BASE/'deepseek_20/report.json').read_text(encoding='utf-8'));before={c['id']:c for c in baseline['cases']};retrieval_before=json.loads((BASE/'validation_20/report.json').read_text(encoding='utf-8'));rb={c['id']:c for c in retrieval_before['cases']};rows=[]
    for c in cases:
        a=answers[c['id']];g=c['gold_evidence'];pairs={(int(d),sid) for d,es in g.items() for e in es for sid in e['sentences']};cites={(r['doc_id'],sid) for r in a['answer']['citations'] for sid in r['sentence_ids']};previous=before[c['id']]
        rows.append({**a,'gold_label':c['gold_label'],'label_match':a['answer']['label']==c['gold_label'],'citation_hits_gold_sentence':bool(cites&pairs) if pairs else None,'before_label':previous['answer']['label'],'before_label_match':previous['label_match'],'before_paper_hit_at_10':rb[c['id']]['paper_hit_at_10'],'after_paper_hit_at_10':c['paper_hit_at_10'],'before_evidence_hit':rb[c['id']]['finding_evidence_hit'],'after_evidence_hit':c['finding_evidence_hit'],'before_evidence_complete':rb[c['id']]['finding_evidence_complete'],'after_evidence_complete':c['finding_evidence_complete'],'before_answer':previous['answer']})
    usage=collections.Counter();responsefiles=list((ROOT/'responses').glob('*.json'));attempts=[json.loads(p.read_text(encoding='utf-8')) for p in (ROOT/'attempts').glob('*.json')]
    for p in responsefiles:
        resp=json.loads(p.read_text(encoding='utf-8'))
        for k in ('prompt_tokens','completion_tokens','total_tokens','prompt_cache_hit_tokens','prompt_cache_miss_tokens'):usage[k]+=resp.get('usage',{}).get(k,0)
    peak=(usage['prompt_cache_hit_tokens']*.04+(usage['prompt_tokens']-usage['prompt_cache_hit_tokens'])*2+usage['completion_tokens']*8)/1e6
    summary={'completed':20,'label_matches_original_gold':sum(r['label_match'] for r in rows),'before_label_matches_original_gold':sum(r['before_label_match'] for r in rows),'citation_references_valid':20,'claims_citing_a_gold_sentence':sum(r['citation_hits_gold_sentence'] is True for r in rows),'api_request_attempts':len(attempts),'successful_http_responses':len(responsefiles),'validation_retries':sum(a.get('http_response_received',False) and a['status']!='SUCCESS' for a in attempts),'model_usage_all_received_attempts':dict(usage),'estimated_cost_cny_offpeak':round(peak/2,6),'estimated_cost_cny_peak':round(peak,6),'elapsed_seconds':round(time.monotonic()-START,2)}
    result={'status':'COMPLETED','model':MODEL,'thinking':'disabled','same_system_prompt_as_baseline':True,'same_max_tokens':1600,'same_claims':True,'retrieval_version':'2.0','summary':summary,'limitations':['These20 training claims were previously inspected and serve as development regression cases, not an independent held-out test.','Model sampling remains stochastic; there is only one completed answer per condition.','Context composition and structured metadata changed; this is a combined pipeline comparison, not an isolated causal graph-structure ablation.','Original gold has suspected scope/label mismatches; raw agreement is not unambiguous factual accuracy.','Cost is estimated from returned token usage; requests without usage may incur unreported charges.'],'cases':rows};write(ROOT/'report.json',result);(ROOT/'answers.jsonl').write_text(''.join(json.dumps(r,ensure_ascii=False)+'\n' for r in rows),encoding='utf-8')
    STATE['phase']='COMPLETED';log('FINISHED',exit_code=0,summary=summary);return result
def main():
    for folder in ('requests','responses','answers','attempts'):(ROOT/folder).mkdir(exist_ok=True)
    log('STARTED',model=MODEL,thinking='disabled');source=BASE/'retrieval_v2/retrieval_report.json';cases=json.loads(source.read_text(encoding='utf-8'))['cases'];baseline=json.loads((BASE/'deepseek_20/config.json').read_text(encoding='utf-8'));assert SYSTEM==baseline['system_prompt'];assert [c['id'] for c in cases]==baseline['claim_ids']
    # Freeze all requests before the first paid call and retain matching old/new settings.
    for c in cases:
        ctx=packet(c);assert len(ctx['findings'])<=50 and len(ctx['ranked_papers'])<=10;assert set(ctx)=={'claim','ranked_papers','findings','entities','sentences','retrieval_note'}
        write(ROOT/'requests'/f"{c['id']}.json",{'model':MODEL,'messages':[{'role':'system','content':SYSTEM},{'role':'user','content':json.dumps(ctx,ensure_ascii=False,separators=(',',':'))}],'thinking':{'type':'disabled'},'max_tokens':1600,'response_format':{'type':'json_object'}})
    write(ROOT/'config.json',{'model':MODEL,'system_prompt':SYSTEM,'thinking':'disabled','max_tokens':1600,'workers':2,'max_attempts':2,'retrieval_sha256':sha(source),'blind_retrieval_sha256':sha(BASE/'retrieval_v2/blind_retrieval_20.json'),'baseline_report_sha256':sha(BASE/'deepseek_20/report.json'),'claim_ids':[c['id'] for c in cases],'source_code_sha256':sha(Path(__file__)),'baseline_settings_equal':True})
    secret=protect((BASE/'deepseek_20/.secrets/deepseek.dpapi').read_bytes(),True).decode();answers={};STATE['phase']='first answer'
    a,reused=request(cases[0],secret);answers[a['id']]=a;STATE['done']=1;log('PROGRESS',claim_id=a['id'],label=a['answer']['label'],reused=reused)
    STATE['phase']='20 model answers and references'
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        futures={pool.submit(request,c,secret):c['id'] for c in cases[1:]}
        for future in concurrent.futures.as_completed(futures):
            a,reused=future.result();answers[a['id']]=a;STATE['done']=len(answers);log('PROGRESS',claim_id=a['id'],label=a['answer']['label'],reused=reused,eta_seconds=round((time.monotonic()-START)/len(answers)*(20-len(answers))))
    STATE['phase']='post-answer scoring';result=finish(cases,answers);print(json.dumps(result['summary'],ensure_ascii=False))
if __name__=='__main__':
    done=threading.Event()
    def heartbeat():
        while not done.wait(45):log('HEARTBEAT',elapsed_seconds=round(time.monotonic()-START))
    threading.Thread(target=heartbeat,daemon=True).start()
    try:main()
    except BaseException as e:STATE['phase']='FAILED';log('FAILED',exit_code=1,error=str(e));raise
    finally:done.set()
