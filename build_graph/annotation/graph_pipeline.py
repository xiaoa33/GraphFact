"""SciFact offline annotation and separate training-evidence coverage audit.

No training claim or gold evidence enters an extraction request.
"""
from __future__ import annotations
import argparse, concurrent.futures, datetime as dt, hashlib, json, os
from pathlib import Path
import random, re, subprocess, sys, threading, time, urllib.error, urllib.request

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / '_vendor'))
from jsonschema import Draft202012Validator

def now(): return dt.datetime.now().astimezone().isoformat(timespec='seconds')
def read(path): return json.loads(Path(path).read_text(encoding='utf-8'))
def digest(path): return hashlib.sha256(Path(path).read_bytes()).hexdigest()
def dump(path, value):
    path=Path(path); path.parent.mkdir(parents=True,exist_ok=True)
    tmp=path.with_name(path.name+'.tmp')
    tmp.write_text(json.dumps(value,ensure_ascii=False,indent=2,allow_nan=False)+'\n',encoding='utf-8')
    tmp.replace(path)
def jsonl(path): return [json.loads(line) for line in Path(path).read_text(encoding='utf-8').splitlines() if line.strip()]

class Paused(Exception): pass

def load_key():
    if os.environ.get('OPENLUX_API_KEY'): return os.environ['OPENLUX_API_KEY']
    secret=ROOT/'.secrets'/'api_key.dpapi'
    # ConvertFrom-SecureString's Windows DPAPI output is hex-encoded DATA_BLOB.
    # Decode directly to avoid PowerShell child-module/encoding dependencies.
    import ctypes
    from ctypes import wintypes
    class Blob(ctypes.Structure):
        _fields_=[('size',wintypes.DWORD),('data',ctypes.POINTER(ctypes.c_ubyte))]
    raw=bytes.fromhex(secret.read_text(encoding='utf-8-sig').strip())
    memory=(ctypes.c_ubyte*len(raw)).from_buffer_copy(raw)
    source=Blob(len(raw),memory);destination=Blob()
    crypt=ctypes.WinDLL('crypt32',use_last_error=True)
    if not crypt.CryptUnprotectData(ctypes.byref(source),None,None,None,None,0,ctypes.byref(destination)):
        raise RuntimeError('Could not decrypt user-scoped DPAPI credential; Windows error '+str(ctypes.get_last_error()))
    try:return ctypes.string_at(destination.data,destination.size).decode('utf-16-le')
    finally:
        ctypes.memset(destination.data,0,destination.size)
        ctypes.windll.kernel32.LocalFree(destination.data)

def redact(value):
    return re.sub(r'sk-[A-Za-z0-9_-]+','[REDACTED]',str(value))[:1800]

def structural_errors(annotation, paper, validator):
    errors=[]
    for e in sorted(validator.iter_errors(annotation),key=lambda e:str(list(e.path))):
        errors.append(f'{list(e.path)}: {e.message[:220]}')
    if errors: return errors[:30], []
    sentences=paper['abstract']; warnings=[]
    if annotation['doc_id']!=paper['doc_id']: errors.append('doc_id does not match input')
    entities={e['entity_id']:e for e in annotation['entities']}
    if len(entities)!=len(annotation['entities']): errors.append('duplicate entity_id')
    findings=annotation['findings']
    if len({f['finding_id'] for f in findings})!=len(findings): errors.append('duplicate finding_id')
    status=annotation['extraction_status']
    if (status=='COMPLETED')!=bool(findings): errors.append('extraction_status inconsistent with findings')
    if status=='UNUSABLE' and entities: errors.append('UNUSABLE must have no entities')
    if status=='UNUSABLE' and annotation['document_assessment']['content_quality']!='UNUSABLE': errors.append('UNUSABLE quality/status mismatch')
    for e in entities.values():
        for mention in e['mentions']:
            sid=mention['sentence_id']
            if not 0<=sid<len(sentences): errors.append(f"entity {e['entity_id']} invalid sentence_id {sid}")
            elif mention['text'] not in sentences[sid]: errors.append(f"entity {e['entity_id']} mention is not an exact source substring: {mention['text'][:100]}")
    for f in findings:
        fid=f['finding_id']; ev=f['evidence']; evidence=set(ev['result_sentence_ids']+ev['context_sentence_ids'])
        if any(not 0<=sid<len(sentences) for sid in evidence): errors.append(f'{fid}: invalid evidence sentence index')
        if set(ev['result_sentence_ids'])&set(ev['context_sentence_ids']): warnings.append(f'{fid}: overlapping result/context evidence')
        def walk(value):
            if isinstance(value,dict):
                for k,v in value.items():
                    if k=='entity_id' and v not in entities: errors.append(f'{fid}: unknown entity_id {v}')
                    if k in ('entity_ids','reference_entity_ids'):
                        for eid in v:
                            if eid not in entities: errors.append(f'{fid}: unknown entity_id {eid}')
                    if k=='sentence_ids':
                        for sid in v:
                            if sid not in evidence: errors.append(f'{fid}: field source {sid} not in result/context evidence')
                    walk(v)
            elif isinstance(value,list):
                for v in value: walk(v)
        walk(f)
        for side in ['subject','object']:
            part=f[side]; n=len(part['members'])
            if part['combination']=='SINGLE' and n!=1: errors.append(f'{fid}: SINGLE must have one member')
            if part['combination'] in ('ALL_OF','ANY_OF','COMPOSITE') and n<2: errors.append(f'{fid}: group must have at least two members')
            if part['combination']=='UNRESOLVED' and not set(f['review_flags'])&{'COMPLEX_LOGIC','AMBIGUOUS_SCOPE'}: errors.append(f'{fid}: unresolved logic needs review flag')
        for measure in f['measurements']:
            source='\n'.join(sentences[sid] for sid in measure['sentence_ids'] if 0<=sid<len(sentences))
            for k in ['estimate','interval','dispersion','p_value']:
                q=measure[k]
                if q and q['raw_text'] not in source:
                    errors.append(f'{fid}: {k}.raw_text must be a verbatim source substring: {q["raw_text"][:100]}')
                if q and q.get('lower') is not None and q.get('upper') is not None and q['lower']>q['upper']:
                    errors.append(f'{fid}: {k} lower > upper')
                if k=='p_value' and q and q.get('value') is not None and not 0<=q['value']<=1:
                    errors.append(f'{fid}: p_value outside [0,1]')
        if f['relation']['direction']=='NO_CHANGE' and f['relation']['significance']=='NOT_SIGNIFICANT':
            warnings.append(f'{fid}: check NO_CHANGE vs nonsignificant distinction')
        if f['review_flags']: warnings.append(f'{fid}: model review flags: {f["review_flags"]}')
    return errors[:30], warnings

AUDIT_SCHEMA={
 'type':'object','additionalProperties':False,
 'properties':{
  'claim_id':{'type':'integer'},
  'coverage':{'type':'string','enum':['COMPLETE','PARTIAL','MISSING','WRONG','UNASSESSABLE']},
  'finding_refs':{'type':'array','items':{'type':'object','properties':{'doc_id':{'type':'integer'},'finding_id':{'type':'string'}},'required':['doc_id','finding_id'],'additionalProperties':False}},
  'preserved_facts':{'type':'array','items':{'type':'string'}},
  'missing_or_distorted_facts':{'type':'array','items':{'type':'string'}},
  'explanation':{'type':'string'}},
 'required':['claim_id','coverage','finding_refs','preserved_facts','missing_or_distorted_facts','explanation']}

class Run:
    def __init__(self, run_dir):
        self.path=Path(run_dir).resolve(); self.path.mkdir(parents=True,exist_ok=True)
        self.config=read(self.path/'config.json')
        for name, expected in self.config['frozen_hashes'].items():
            if digest(ROOT/name)!=expected: raise RuntimeError(f'Frozen input changed: {name}')
        self.schema=read(ROOT/'spec'/'extraction.schema.json'); Draft202012Validator.check_schema(self.schema)
        self.validator=Draft202012Validator(self.schema)
        self.prompt=(ROOT/'spec'/'抽取提示词.txt').read_text(encoding='utf-8')
        self.docs=jsonl(ROOT/'data'/'corpus.jsonl'); self.by_id={d['doc_id']:d for d in self.docs}
        self.claims=jsonl(self.path/'audit_claims_50.jsonl')
        self.key=load_key(); self.lock=threading.RLock(); self.stop=threading.Event()
        self.started=time.monotonic(); self.phase='INITIALIZING'; self.active={}; self.new_durations=[]
        self.reused=0; self.processed=0; self.target=len(self.docs); self.fatal=None
        self.mode=read(self.path/'api_mode.json') if (self.path/'api_mode.json').exists() else {'response_format':'json_schema','token_parameter':'max_tokens'}
        self.last_heartbeat=time.monotonic()

    def log(self,event,**data):
        with self.lock:
            record={'time':now(),'event':event,'phase':self.phase,**data}
            with (self.path/'progress.log').open('a',encoding='utf-8') as stream:
                stream.write(json.dumps(record,ensure_ascii=False)+'\n')

    def heartbeat(self):
        while not self.stop.wait(60):
            with self.lock:
                durations=list(self.new_durations)
                mean=sum(durations)/len(durations) if durations else None
                left=max(0,self.target-self.processed)
                eta=round(mean*left/max(1,self.config['workers'])) if mean is not None else None
                self.log('HEARTBEAT',completed=self.processed,total=self.target,percent=round(100*self.processed/max(1,self.target),2),active=list(self.active.values()),eta_seconds=eta,eta_note='unknown' if eta is None else 'rough estimate from new completed requests including retries; reused results excluded')
                dump(self.path/'live_status.json',{'time':now(),'phase':self.phase,'completed':self.processed,'total':self.target,'active':list(self.active.values()),'eta_seconds':eta})

    def api(self,messages,schema,request_dir,output_tokens=24000):
        request_dir.mkdir(parents=True,exist_ok=True)
        for network_attempt in range(1,7):
            mode=dict(self.mode)
            payload={'model':self.config['model'],'messages':messages,mode['token_parameter']:output_tokens,'stream':False}
            if mode['response_format']=='json_schema':
                actual=dict(schema); actual.pop('$schema',None); actual.pop('title',None)
                payload['response_format']={'type':'json_schema','json_schema':{'name':'scientific_annotation','strict':True,'schema':actual}}
            else:
                payload['response_format']={'type':'json_object'}
                payload['messages']=[{'role':'system','content':'Follow this complete JSON Schema.\n'+json.dumps(schema,ensure_ascii=False,separators=(',',':'))},*messages]
            # Authorization is intentionally excluded from every saved object/log.
            dump(request_dir/f'request_{network_attempt}.json',payload)
            req=urllib.request.Request(self.config['base_url'].rstrip('/')+'/chat/completions',data=json.dumps(payload,ensure_ascii=False).encode(),headers={'Authorization':'Bearer '+self.key,'Content-Type':'application/json'})
            started=time.monotonic()
            try:
                with urllib.request.urlopen(req,timeout=self.config['http_timeout_seconds']) as response:
                    data=json.loads(response.read().decode('utf-8'))
                dump(request_dir/f'response_{network_attempt}.json',data)
                if data.get('error'): raise RuntimeError(redact(data['error']))
                choice=data['choices'][0]; content=choice['message'].get('content') or ''
                if isinstance(content,list): content=''.join(x.get('text','') for x in content)
                dump(request_dir/'response_meta.json',{'requested_model':self.config['model'],'reported_model':data.get('model'),'usage':data.get('usage'),'finish_reason':choice.get('finish_reason'),'duration_seconds':round(time.monotonic()-started,3),'api_mode':mode})
                if choice.get('finish_reason') not in ('stop',None): raise ValueError('Incomplete response finish_reason='+str(choice.get('finish_reason')))
                content=content.strip()
                if content.startswith('```'): content=re.sub(r'^```(?:json)?\s*|\s*```$','',content)
                return json.loads(content),data.get('usage',{}),round(time.monotonic()-started,3)
            except urllib.error.HTTPError as error:
                detail=redact(error.read().decode('utf-8','replace'))
                self.log('HTTP_RETRY',http_status=error.code,attempt=network_attempt,request=str(request_dir.relative_to(self.path)),detail=detail)
                dump(request_dir/f'http_error_{network_attempt}.json',{'status':error.code,'detail':detail})
                if error.code in (400,404,422) and any(x in detail.lower() for x in ['response_format','json_schema','structured output']):
                    with self.lock:
                        self.mode['response_format']='json_object';dump(self.path/'api_mode.json',self.mode)
                    continue
                if error.code in (400,422) and 'max_tokens' in detail and self.mode['token_parameter']=='max_tokens':
                    with self.lock:
                        self.mode['token_parameter']='max_completion_tokens';dump(self.path/'api_mode.json',self.mode)
                    continue
                if error.code in (401,402,403,404) or any(x in detail.lower() for x in ['insufficient_quota','insufficient balance','余额不足','not enough credit']):
                    raise Paused(f'HTTP {error.code}: '+detail)
                if error.code not in (408,409,429,500,502,503,504): raise RuntimeError(f'HTTP {error.code}: '+detail)
            except (TimeoutError, OSError) as error:
                self.log('NETWORK_RETRY',attempt=network_attempt,request=str(request_dir.relative_to(self.path)),detail=redact(error))
            if network_attempt<6: time.sleep(min(120,5*2**(network_attempt-1))+random.uniform(0,2))
        raise RuntimeError('Network retries exhausted; request remains incomplete')

    def annotate(self,paper):
        did=paper['doc_id']; status_path=self.path/'state'/f'{did}.json'
        with self.lock: self.active[did]={'doc_id':did,'stage':'EXTRACTING','started':now()}
        start=time.monotonic(); attempts=read(status_path).get('attempts',0) if status_path.exists() else 0
        feedback=[]
        try:
            for round_index in range(self.config['semantic_attempts']):
                attempts+=1; directory=self.path/'requests'/str(did)/f'attempt_{attempts:02}'
                message={'doc_id':did,'title':paper['title'],'abstract':[{'sentence_id':i,'text':text} for i,text in enumerate(paper['abstract'])]}
                messages=[{'role':'system','content':self.prompt},{'role':'user','content':json.dumps(message,ensure_ascii=False)}]
                if feedback: messages.append({'role':'user','content':'The previous attempt failed validation. Generate the full corrected annotation from the original paper; do not invent missing information. Validation errors:\n'+json.dumps(feedback,ensure_ascii=False)})
                try:
                    result,usage,api_seconds=self.api(messages,self.schema,directory,output_tokens=24000 if round_index==0 else 40000)
                    errors,warnings=structural_errors(result,paper,self.validator)
                    dump(directory/'validation.json',{'errors':errors,'warnings':warnings})
                    if errors: feedback=errors; self.log('VALIDATION_RETRY',doc_id=did,attempt=attempts,errors=errors);continue
                    dump(self.path/'annotations'/f'{did}.json',result)
                    duration=round(time.monotonic()-start,3)
                    state={'doc_id':did,'status':'VALIDATED','updated':now(),'attempts':attempts,'duration_seconds':duration,'usage':usage,'api_seconds_last_call':api_seconds,'finding_count':len(result['findings']),'entity_count':len(result['entities']),'warnings':warnings,'extraction_status':result['extraction_status']}
                    dump(status_path,state)
                    with self.lock:
                        self.processed+=1;self.new_durations.append(duration)
                        self.log('ITEM_COMPLETED',doc_id=did,completed=self.processed,total=self.target,percent=round(100*self.processed/self.target,2),findings=len(result['findings']),warnings=len(warnings),elapsed_seconds=duration)
                    return True
                except Paused: raise
                except Exception as error:
                    feedback=[redact(error)];dump(directory/'processing_error.json',{'error':feedback[0]})
                    self.log('EXTRACTION_RETRY',doc_id=did,attempt=attempts,error=feedback[0])
            dump(status_path,{'doc_id':did,'status':'FAILED','updated':now(),'attempts':attempts,'errors':feedback})
            self.log('ITEM_FAILED',doc_id=did,attempts=attempts,errors=feedback)
            return False
        finally:
            with self.lock: self.active.pop(did,None)

    def execute_docs(self,ids,workers):
        remaining=[]
        for did in ids:
            state=self.path/'state'/f'{did}.json';annotation=self.path/'annotations'/f'{did}.json'
            if state.exists() and read(state).get('status')=='VALIDATED' and annotation.exists():
                # Revalidate every reused result; existence alone is not success.
                errors,_=structural_errors(read(annotation),self.by_id[did],self.validator)
                if not errors:
                    self.processed+=1;self.reused+=1;continue
            remaining.append(did)
        self.log('STAGE_STARTED',total=len(ids),reused=self.reused,pending=len(remaining),workers=workers)
        # Submit at most workers requests ahead so a credential/quota failure stops promptly.
        source=iter(remaining); pending={}; fatal=None
        with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
            def fill():
                while len(pending)<workers:
                    try: did=next(source)
                    except StopIteration:break
                    pending[pool.submit(self.annotate,self.by_id[did])]=did
            fill()
            while pending:
                finished,_=concurrent.futures.wait(pending,timeout=1,return_when=concurrent.futures.FIRST_COMPLETED)
                for future in finished:
                    did=pending.pop(future)
                    try: future.result()
                    except Paused as error:fatal=redact(error)
                    except Exception as error:self.log('UNHANDLED_ITEM_ERROR',doc_id=did,error=redact(error))
                if not fatal:fill()
            if fatal:raise Paused(fatal)

    def audit(self):
        self.phase='TRAIN_CLAIM_COVERAGE_AUDIT';self.log('STAGE_STARTED',total=len(self.claims),note='Known-evidence coverage evaluation; not autonomous retrieval or fact-verification accuracy.')
        complete=0
        for claim in self.claims:
            cid=claim['id'];dest=self.path/'claim_audit'/f'{cid}.json'
            if dest.exists() and read(dest).get('status')=='VALIDATED':complete+=1;continue
            papers=[];sentence_coverage=[];valid_refs=set();missing_docs=[]
            for did_text,groups in claim['evidence'].items():
                did=int(did_text);ap=self.path/'annotations'/f'{did}.json'
                sp=self.path/'state'/f'{did}.json'
                if not ap.exists() or not sp.exists() or read(sp).get('status')!='VALIDATED':missing_docs.append(did);continue
                annotation=read(ap);gold={s for g in groups for s in g['sentences']}
                matched=[f for f in annotation['findings'] if gold&set(f['evidence']['result_sentence_ids']+f['evidence']['context_sentence_ids'])]
                # Full document findings are included: audit must not confuse missing sentence citation with missing semantics.
                for f in annotation['findings']:valid_refs.add((did,f['finding_id']))
                papers.append({'doc_id':did,'title':self.by_id[did]['title'],'abstract':[{'sentence_id':i,'text':s} for i,s in enumerate(self.by_id[did]['abstract'])],'gold_evidence_groups':[g['sentences'] for g in groups],'annotation':annotation})
                result_union={s for f in annotation['findings'] for s in f['evidence']['result_sentence_ids']}
                all_union=result_union|{s for f in annotation['findings'] for s in f['evidence']['context_sentence_ids']}
                sentence_coverage.append({'doc_id':did,'gold_groups':[g['sentences'] for g in groups],'any_complete_result_group':any(set(g['sentences'])<=result_union for g in groups),'any_complete_result_or_context_group':any(set(g['sentences'])<=all_union for g in groups),'overlapping_findings':[f['finding_id'] for f in matched]})
            if missing_docs:
                dump(dest,{'status':'BLOCKED','claim_id':cid,'missing_annotation_doc_ids':missing_docs});continue
            system=('You independently audit whether extracted structured knowledge preserves the scientific evidence relevant to a training claim. '
                    'This is a known-evidence coverage audit, not a truth-label classification or retrieval experiment. '
                    'Read original evidence with surrounding context and compare to the annotation. '
                    'Gold evidence sentence groups are alternatives; sentences inside one group act together. '
                    'A sentence ID appearing as background is not sufficient: subject, intervention, outcome, direction/negation, conditions and numerical meaning must be retained in findings. '
                    'Relevant evidence may refute the claim; this is still COMPLETE when faithfully retained. '
                    'COMPLETE means essential evidence retained; PARTIAL means some essential facts missing; MISSING means no relevant finding; WRONG means a relevant finding distorts evidence; UNASSESSABLE means cannot decide. '
                    'Use only supplied documents. Reference existing finding IDs, report missing/distorted facts specifically, write explanation in Chinese. Output JSON matching the schema.')
            messages=[{'role':'system','content':system},{'role':'user','content':json.dumps({'claim_id':cid,'claim':claim['claim'],'papers':papers},ensure_ascii=False)}]
            with self.lock:self.active['audit']={'claim_id':cid,'stage':'MODEL_COVERAGE_AUDIT','started':now()}
            result=None;errors=[]
            for attempt in range(1,4):
                try:
                    attempt_dir=self.path/'audit_requests'/str(cid)/f'attempt_{attempt}_{int(time.time())}'
                    audit_messages=list(messages)
                    if errors:audit_messages.append({'role':'user','content':'Correct these output errors: '+json.dumps(errors,ensure_ascii=False)})
                    result,usage,duration=self.api(audit_messages,AUDIT_SCHEMA,attempt_dir,output_tokens=5000)
                    errors=[e.message for e in Draft202012Validator(AUDIT_SCHEMA).iter_errors(result)]
                    if result.get('claim_id')!=cid:errors.append('claim_id mismatch')
                    for r in result.get('finding_refs',[]):
                        if (r['doc_id'],r['finding_id']) not in valid_refs:errors.append('nonexistent finding reference')
                    if result.get('coverage') in ('COMPLETE','PARTIAL','WRONG') and not result.get('finding_refs'):errors.append('coverage conclusion requires finding references')
                    if errors:continue
                    dump(dest,{'status':'VALIDATED','claim_id':cid,'model_review':result,'sentence_coverage':sentence_coverage,'gold_labels':sorted({g['label'] for groups in claim['evidence'].values() for g in groups}),'usage':usage,'api_seconds':duration,'note':'Independent model audit, not a human gold annotation or autonomous retrieval result.'})
                    complete+=1;break
                except Paused:raise
                except Exception as error:errors=[redact(error)]
            else:dump(dest,{'status':'FAILED','claim_id':cid,'errors':errors,'sentence_coverage':sentence_coverage})
            with self.lock:self.active.pop('audit',None)
            self.log('AUDIT_ITEM_COMPLETED',claim_id=cid,completed=complete,total=len(self.claims),percent=round(100*complete/len(self.claims),2),coverage=result.get('coverage') if result else None)
        self.write_audit_summary()

    def write_audit_summary(self):
        from collections import Counter
        results=[read(p) for p in sorted((self.path/'claim_audit').glob('*.json'))] if (self.path/'claim_audit').exists() else []
        valid=[r for r in results if r.get('status')=='VALIDATED'];counts=Counter(r['model_review']['coverage'] for r in valid)
        summary={'requested':len(self.claims),'validated':len(valid),'coverage_counts':dict(counts),'failed_or_blocked':len(results)-len(valid),'not_yet_produced':len(self.claims)-len(results),'evaluation_scope':'Training-set known-evidence coverage, not autonomous retrieval or verification accuracy. No gold claims were supplied to extraction.'}
        dump(self.path/'claim_audit_summary.json',summary)
        lines=['# 50条训练命题证据覆盖核验', '',f'已核验 {len(valid)}/{len(self.claims)}；分布：{dict(counts)}。','',summary['evaluation_scope'],'','句号覆盖与语义覆盖分别统计；语义结论来自独立模型复核，未当作人工金标准。','', '| claim_id | 覆盖结论 | 模型复核说明 |','|---|---|---|']
        for r in valid:lines.append(f"| {r['claim_id']} | {r['model_review']['coverage']} | {r['model_review']['explanation'].replace('|','/').replace(chr(10),' ')} |")
        (self.path/'命题证据核验报告.md').write_text('\n'.join(lines)+'\n',encoding='utf-8')

    def aggregate(self):
        states=[read(p) for p in (self.path/'state').glob('*.json')] if (self.path/'state').exists() else []
        valid=[s for s in states if s['status']=='VALIDATED'];failed=[s for s in states if s['status']!='VALIDATED']
        total_findings=sum(s.get('finding_count',0) for s in valid)
        statuses={x:sum(s.get('extraction_status')==x for s in valid) for x in ['COMPLETED','NO_ASSERTIONS','UNUSABLE']}
        all_usage={};request_count=0
        for p in list((self.path/'requests').glob('*/*/response_*.json'))+list((self.path/'audit_requests').glob('*/*/response_*.json')):
            if p.name=='response_meta.json':continue
            data=read(p);request_count+=1
            for k,v in data.get('usage',{}).items():
                if isinstance(v,(int,float)):all_usage[k]=all_usage.get(k,0)+v
        report={'time':now(),'model':self.config['model'],'total_documents':len(self.docs),'validated_documents':len(valid),'failed_documents':len(failed),'not_yet_processed':len(self.docs)-len(states),'finding_count':total_findings,'extraction_status_counts':statuses,'documents_with_warnings':sum(bool(s.get('warnings')) for s in valid),'response_count_including_retries_and_audits':request_count,'reported_usage_sum':all_usage,'note':'Schema/reference validation is not a semantic accuracy guarantee. Provider prices were not assumed.'}
        dump(self.path/'summary.json',report)
        final=self.path/'annotations.jsonl';tmp=final.with_suffix('.jsonl.tmp')
        with tmp.open('w',encoding='utf-8') as stream:
            for d in self.docs:
                if any(s['doc_id']==d['doc_id'] for s in valid):
                    stream.write(json.dumps(read(self.path/'annotations'/f"{d['doc_id']}.json"),ensure_ascii=False)+'\n')
        tmp.replace(final)
        return report

    def run(self,phase):
        # Cross-process Windows advisory lock is released automatically on crash.
        import msvcrt
        lockfile=(self.path/'worker.lock').open('a+b');lockfile.seek(0);lockfile.write(b'0');lockfile.flush();lockfile.seek(0)
        try:msvcrt.locking(lockfile.fileno(),msvcrt.LK_NBLCK,1)
        except OSError:raise RuntimeError('Another worker already holds this run lock')
        self.log('STARTED',pid=os.getpid(),mode=phase,model=self.config['model'],total_documents=len(self.docs),run_dir=str(self.path))
        monitor=threading.Thread(target=self.heartbeat,daemon=True);monitor.start()
        try:
            if phase=='pilot':
                self.phase='PILOT_EXTRACTION';self.target=len(self.config['pilot_doc_ids'])
                self.execute_docs(self.config['pilot_doc_ids'],workers=2)
                report=self.aggregate()
                passed=all((self.path/'state'/f'{did}.json').exists() and read(self.path/'state'/f'{did}.json')['status']=='VALIDATED' for did in self.config['pilot_doc_ids'])
                dump(self.path/'pilot_result.json',{'passed':passed,'validated_pilot':self.processed,'total_pilot':self.target,'elapsed_seconds':round(time.monotonic()-self.started,2),'summary':report})
                self.log('PILOT_FINISHED',passed=passed,completed=self.processed,total=self.target)
                return 0 if passed else 2
            if not read(self.path/'pilot_result.json')['passed']:raise RuntimeError('Pilot must pass before full annotation')
            self.phase='FULL_ANNOTATION';self.target=len(self.docs)
            audit_docs=sorted({int(did) for c in self.claims for did in c['evidence']})
            self.log('FULL_PLAN',workers=self.config['workers'],audit_documents_first=len(audit_docs),note='Scheduling only: extraction requests contain papers only, never claims/gold evidence.')
            self.execute_docs(audit_docs,self.config['workers'])
            # Produce requested 50-claim report early, then finish the remaining corpus.
            self.audit();self.aggregate()
            self.phase='FULL_ANNOTATION'
            self.execute_docs([d['doc_id'] for d in self.docs if d['doc_id'] not in set(audit_docs)],self.config['workers'])
            # One bounded recovery pass; completed results are never re-requested.
            failed=[read(p)['doc_id'] for p in (self.path/'state').glob('*.json') if read(p)['status']=='FAILED']
            if failed:
                self.phase='FAILED_DOCUMENT_RECOVERY';self.execute_docs(failed,max(1,self.config['workers']//2))
            self.audit();self.phase='AGGREGATING';report=self.aggregate()
            complete=report['validated_documents']==len(self.docs) and read(self.path/'claim_audit_summary.json')['validated']==len(self.claims)
            self.phase='COMPLETED' if complete else 'PARTIAL'
            self.log('FINISHED',status=self.phase,exit_code=0 if complete else 2,summary=report)
            dump(self.path/'final_status.json',{'time':now(),'status':self.phase,'exit_code':0 if complete else 2})
            return 0 if complete else 2
        except Paused as error:
            self.phase='PAUSED';self.log('PAUSED',reason=redact(error),exit_code=3)
            dump(self.path/'final_status.json',{'time':now(),'status':'PAUSED','exit_code':3,'reason':redact(error)})
            self.aggregate();return 3
        finally:
            self.stop.set();monitor.join(timeout=1);lockfile.close()

def supervise(run_dir):
    path=Path(run_dir).resolve();log=path/'supervisor.log'
    for attempt in range(1,6):
        with log.open('a',encoding='utf-8') as stream:
            stream.write(f'{now()} START attempt={attempt}\n');stream.flush()
            child=subprocess.Popen([sys.executable,'-u',str(Path(__file__).resolve()),'--run-dir',str(path),'--phase','full'],stdout=stream,stderr=stream,creationflags=0x08000000)
            dump(path/'process.json',{'supervisor_pid':os.getpid(),'worker_pid':child.pid,'attempt':attempt,'started':now()})
            code=child.wait();stream.write(f'{now()} EXIT code={code}\n')
        if code in (0,2,3):return code
        time.sleep(15)
    dump(path/'supervisor_failed.json',{'time':now(),'status':'FAILED','reason':'Five unexpected worker exits; manual inspection required.'})
    return 1

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--run-dir',required=True);parser.add_argument('--phase',choices=['pilot','full'],default='full');parser.add_argument('--supervise',action='store_true')
    args=parser.parse_args()
    try: sys.exit(supervise(args.run_dir) if args.supervise else Run(args.run_dir).run(args.phase))
    except Exception as error:
        print(now(),'FATAL',redact(error),flush=True);sys.exit(1)
