"""Sentence-centered graph retrieval. No external model call or gold inputs."""
import argparse,collections,datetime,hashlib,json,re,sqlite3,sys,time,threading,copy
from pathlib import Path
ROOT=Path(__file__).resolve().parent;BASE=ROOT.parent
sys.path.insert(0,str(BASE/'retrieval_v2'))
import retrieval_v2 as v2
v2.ROOT=ROOT
CHAR_BUDGET=48000;WINDOW=2;VERSION='3.0'
def compact(x):return json.dumps(x,ensure_ascii=False,separators=(',',':'),sort_keys=True)
def write(p,x):
    tmp=p.with_suffix(p.suffix+'.tmp');tmp.write_text(json.dumps(x,ensure_ascii=False,indent=2)+'\n',encoding='utf-8');tmp.replace(p)
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def log(event,phase,done=0,total=20,**fields):
    fill=int(24*done/total) if total else 0
    with (ROOT/'progress.log').open('a',encoding='utf-8') as f:f.write(datetime.datetime.now().astimezone().isoformat(timespec='seconds')+f' {event} [{"#"*fill}{"."*(24-fill)}] {done}/{total} {done/total*100 if total else 0:.1f}% '+compact({'phase':phase,**fields})+'\n')
def build_index():
    ROOT.mkdir(exist_ok=True);dest=ROOT/'sentence_index.sqlite'
    if dest.exists():
        db=sqlite3.connect(dest);assert db.execute('SELECT count(*) FROM sentences').fetchone()[0]==45952;db.close();return
    log('STARTED','build all-sentence index',0,45952,api_calls=0)
    source=BASE/'kg_ready/bundle/graph.sqlite';src=sqlite3.connect('file:'+source.as_posix()+'?mode=ro',uri=True);tmp=dest.with_suffix('.building')
    if tmp.exists():raise RuntimeError('Unpublished sentence index exists; inspect before resuming')
    db=sqlite3.connect(tmp);db.executescript('''CREATE TABLE sentences(key TEXT PRIMARY KEY,node_id TEXT UNIQUE,doc_id INTEGER,sentence_id INTEGER,text TEXT,section TEXT); CREATE INDEX by_doc ON sentences(doc_id,sentence_id); CREATE VIRTUAL TABLE sentence_fts USING fts5(key UNINDEXED,doc_id UNINDEXED,text,tokenize='porter unicode61');''')
    for i,(nid,payload) in enumerate(src.execute("SELECT id,props_json FROM nodes WHERE label='Sentence'"),1):
        p=json.loads(payload);key=f"{p['doc_id']}:{p['sentence_id']}";section='conclusion' if re.match(r'\s*(CONCLUSIONS?|INTERPRETATION|CONCLUSIONS AND RELEVANCE)\b',p['text'],re.I) else 'result' if re.match(r'\s*(RESULTS?|FINDINGS)\b',p['text'],re.I) else 'unspecified'
        db.execute('INSERT INTO sentences VALUES(?,?,?,?,?,?)',(key,nid,p['doc_id'],p['sentence_id'],p['text'],section));db.execute('INSERT INTO sentence_fts VALUES(?,?,?)',(key,p['doc_id'],v2.norm(p['text'])))
        if i%5000==0:db.commit();log('PROGRESS','build all-sentence index',i,45952)
    db.commit();assert i==45952 and db.execute('PRAGMA integrity_check').fetchone()[0]=='ok';db.close();src.close();tmp.replace(dest);log('FINISHED','build all-sentence index',45952,45952,api_calls=0)
def stripped(obj,names):
    """Pool identical conditions without pooling identities or distinct conditions."""
    if isinstance(obj,list):return [stripped(v,names) for v in obj]
    if not isinstance(obj,dict):return obj
    result={}
    for key,value in obj.items():
        if key=='sentence_ids':continue # source sentence text/provenance is held separately
        if key=='entity_id':result['entity_name']=names.get(value,value)
        elif key in ('entity_ids','reference_entity_ids'):result[key.replace('ids','names')]=[names.get(v,v) for v in value]
        else:result[key]=stripped(value,names)
    result={k:v for k,v in result.items() if v is not None and not (isinstance(v,(list,dict,str)) and len(v)==0)}
    return result
def group(g):
    return {'text':g.get('text'),'combination':g.get('combination'),'states':[{'operation':m.get('operation'),'aspect':m.get('aspect'),'state_text':m.get('state_text')} for m in g.get('members',[]) if m.get('operation') or m.get('state_text')]}
def metadata(session,text,base):
    docs=[p['doc_id'] for p in base['ranked_papers']];names=collections.defaultdict(dict)
    for row in session.run('MATCH (p:Paper)-[:HAS_SOURCE_ENTITY]->(s:SourceEntity) WHERE p.doc_id IN $docs RETURN s.doc_id AS doc,s.local_entity_id AS local,s.name AS name',docs=docs):names[row['doc']][row['local']]=row['name']
    condition_pool={};comparison_pool={};condition_ids={};comparison_ids={};entities={};findings={}
    def pooled(pool,lookup,doc,value,prefix):
        key=compact([doc,value])
        if key not in lookup:
            ident=prefix+str(len(lookup)+1);lookup[key]=ident;pool[ident]={'doc_id':doc,'value':value}
        return lookup[key]
    for f in base['findings']:
        doc=f['doc_id'];raw=f['structured_context'];fid=f"{doc}/{f['finding_id']}"
        for e in f['entities']:entities[e['entity_id']]={k:v for k,v in e.items() if k!='entity_id'}
        conditions=stripped(raw.get('conditions') or {},names[doc]);comparison=stripped(raw.get('comparison') or {},names[doc])
        findings[fid]={'doc_id':doc,'statement':f['statement'],'relation_category':f['relation_category'],'direction':f['direction'],'polarity':f['polarity'],'origin':f['origin'],'evidence_basis':f['evidence_basis'],'subject':group(raw.get('subject') or {}),'object':group(raw.get('object') or {}),'condition_ref':pooled(condition_pool,condition_ids,doc,conditions,'B'),'comparison_ref':pooled(comparison_pool,comparison_ids,doc,comparison,'C'),'entity_ids':[e['entity_id'] for e in f['entities']],'transitions':f['transitions'],'evidence_keys':[f"{e['doc_id']}:{e['sentence_id']}" for e in f['evidence']]}
    return {'claim':text,'papers':[{'doc_id':p['doc_id'],'title':p['title'],'rank':p['rank']} for p in base['ranked_papers']],'sentences':{},'findings':findings,'entities':entities,'conditions':condition_pool,'comparisons':comparison_pool,'retrieval_note':'Sentence-centered graph evidence; whole paragraphs are not presumed to entail the claim. finding_links record real EVIDENCED_BY edges only. Unlinked/direct/neighbor sentences are independently citable via Paper HAS_SENTENCE, not fabricated Finding links. Conditions with the same content are pooled within each paper; distinct conditions remain separate.'}
def candidates(session,index,text,base):
    docs=[p['doc_id'] for p in base['ranked_papers']];data={};paper_rank={p['doc_id']:p['rank'] for p in base['ranked_papers']};links=collections.defaultdict(dict)
    for f in base['findings']:
        fid=f"{f['doc_id']}/{f['finding_id']}"
        for e in f['evidence']:links[f"{e['doc_id']}:{e['sentence_id']}"][fid]=e['roles']
    # Independent sentences come from ACTUAL Paper-HAS_SENTENCE paths.
    for row in session.run('MATCH (p:Paper)-[:HAS_SENTENCE]->(s:Sentence) WHERE p.doc_id IN $docs RETURN p.doc_id AS paper,s.id AS node_id,s.sentence_id AS sid,s.text AS text',docs=docs):
        key=f"{row['paper']}:{row['sid']}";data[key]={'node_id':row['node_id'],'doc_id':row['paper'],'sentence_id':row['sid'],'text':row['text'],'paper_path_verified':True,'finding_links':links.get(key,{}),'channels':set(),'seed_keys':set(),'score':0.0}
    terms=[t for t in dict.fromkeys(v2.norm(text).split()) if t not in v2.STOP and len(t)>1][:50];query=' OR '.join('"'+t+'"' for t in terms) or '"evidence"';direct={};direct_seeds=set()
    for doc in docs:
        rows=index.execute('SELECT key,-bm25(sentence_fts,0,0,1) FROM sentence_fts WHERE sentence_fts MATCH ? AND doc_id=? ORDER BY bm25(sentence_fts,0,0,1) LIMIT 8',(query,doc)).fetchall()
        for i,(key,score) in enumerate(rows):
            if key in data:direct[key]=score
            if i<4 and key in data:direct_seeds.add(key)
    maximum=max(direct.values(),default=1) or 1;seeds=set(links)|direct_seeds
    for key in seeds:
        if key not in data:raise RuntimeError('Finding evidence is missing its Paper-HAS_SENTENCE path')
        row=data[key]
        if key in links:row['channels'].add('FINDING_EVIDENCE')
        if key in direct_seeds:row['channels'].add('DIRECT_SENTENCE')
        section=index.execute('SELECT section FROM sentences WHERE key=?',(key,)).fetchone()[0]
        result_role=any('result_sentence_ids' in roles for roles in row['finding_links'].values())
        row['score']=direct.get(key,0)/maximum+.15/paper_rank[row['doc_id']]+(.10 if result_role else 0)+(.08 if section=='conclusion' else .03 if section=='result' else 0)
        row['section']=section
    candidate_keys=set(seeds);blocks=[]
    for key in sorted(seeds,key=lambda k:(-data[k]['score'],data[k]['doc_id'],data[k]['sentence_id'])):
        row=data[key];neighbors=[]
        for sid in range(row['sentence_id']-WINDOW,row['sentence_id']+WINDOW+1):
            neighbor=f"{row['doc_id']}:{sid}"
            if neighbor not in data:continue
            candidate_keys.add(neighbor);neighbors.append(neighbor)
            if neighbor!=key:data[neighbor]['channels'].add('NEIGHBOR_CONTEXT');data[neighbor]['seed_keys'].add(key)
        blocks.append({'seed':key,'doc_id':row['doc_id'],'score':row['score'],'sentence_keys':neighbors})
    output={}
    for key in sorted(candidate_keys,key=lambda k:(data[k]['doc_id'],data[k]['sentence_id'])):
        r=data[key];r['channels']=sorted(r['channels']);r['seed_keys']=sorted(r['seed_keys']);r['retrieval_role']='seed' if key in seeds else 'neighbor_context';output[key]=r
    return output,blocks
def pack(meta,candidate,blocks,budget=CHAR_BUDGET):
    """Choose complete seed+neighbor blocks; no gold access, never truncate text."""
    packet={**meta,'sentences':{},'findings':{},'entities':{},'conditions':{},'comparisons':{}}
    dropped=[];picked=[];docs=[p['doc_id'] for p in meta['papers']]
    # Source sentences get priority. Descriptive metadata may never crowd out
    # the evidence itself (the previous implementation exposed this failure).
    sentence_budget=int(budget*.75)
    def rendered(row):
        return {'node_id':row['node_id'],'doc_id':row['doc_id'],'sentence_id':row['sentence_id'],'text':row['text'],'paper_path_verified':True,'finding_links':{},'retrieval_role':row['retrieval_role'],'channels':row['channels']}
    def sync(ctx):
        for fid,f in ctx['findings'].items():f['evidence_keys']=[key for key in meta['findings'][fid]['evidence_keys'] if key in ctx['sentences']]
        for key,s in ctx['sentences'].items():s['finding_links']={fid:roles for fid,roles in candidate[key]['finding_links'].items() if fid in ctx['findings']}
    def attempt(block,limit):
        missing=[k for k in block['sentence_keys'] if k not in packet['sentences']]
        if not missing:return
        for k in missing:packet['sentences'][k]=rendered(candidate[k])
        sync(packet);chars=len(compact(packet))
        if chars>limit:
            for k in missing:del packet['sentences'][k]
            sync(packet)
            dropped.append({'seed':block['seed'],'reason':'CHARACTER_BUDGET','new_sentence_keys':missing});return
        picked.append(block['seed'])
    bydoc={doc:[b for b in blocks if b['doc_id']==doc] for doc in docs}
    for doc in docs:
        if bydoc[doc]:attempt(bydoc[doc][0],sentence_budget)
    for block in blocks:attempt(block,sentence_budget)
    # Add at most two informative Finding descriptions per paper first, pooling
    # shared conditions, then use any remaining room for further sentences.
    fids=[]
    for position in range(2):
        for doc in docs:
            eligible=[fid for fid,f in meta['findings'].items() if f['doc_id']==doc and any(k in packet['sentences'] for k in f['evidence_keys'])]
            if position<len(eligible):fids.append(eligible[position])
    metadata_dropped=[]
    for fid in fids:
        trial=copy.deepcopy(packet);f=copy.deepcopy(meta['findings'][fid]);trial['findings'][fid]=f
        for eid in f['entity_ids']:trial['entities'][eid]=meta['entities'][eid]
        trial['conditions'][f['condition_ref']]=meta['conditions'][f['condition_ref']];trial['comparisons'][f['comparison_ref']]=meta['comparisons'][f['comparison_ref']];sync(trial)
        if len(compact(trial))<=budget:packet=trial
        else:metadata_dropped.append(fid)
    for block in blocks:attempt(block,budget)
    sync(packet);chars=len(compact(packet));assert chars<=budget and packet['sentences']
    return packet,{'character_budget':budget,'initial_sentence_budget':sentence_budget,'characters':chars,'candidate_sentences':len(candidate),'final_sentences':len(packet['sentences']),'findings_in_context':len(packet['findings']),'candidate_blocks':len(blocks),'accepted_seeds':len(set(picked)),'budget_rejected_blocks':len(dropped),'dropped_blocks':dropped,'metadata_dropped':metadata_dropped,'window_radius':WINDOW,'max_papers':10,'max_source_findings':50}
def retrieve_one(session,paper_index,sentence_index,text,budget=CHAR_BUDGET):
    # Search only accepts claim TEXT. All per-question gold data lives outside here.
    base=v2.expand(session,paper_index,v2.search(paper_index,text));meta=metadata(session,text,base);pool,blocks=candidates(session,sentence_index,text,base);ctx,stats=pack(meta,pool,blocks,budget)
    return {'query_text':text,'ranked_papers':base['ranked_papers'],'candidate_sentences':pool,'context':ctx,'packing':stats,'retrieval_inputs':['claim text'],'gold_used_in_retrieval':False}
def retrieve_context(session,text,budget=CHAR_BUDGET):
    """Public app entry: independent of the20-case evaluation files."""
    with sqlite3.connect('file:'+(BASE/'retrieval_v2/search.sqlite').as_posix()+'?mode=ro',uri=True) as pidx:
        with sqlite3.connect('file:'+(ROOT/'sentence_index.sqlite').as_posix()+'?mode=ro',uri=True) as sidx:
            return retrieve_one(session,pidx,sidx,text,budget)
def run():
    build_index();log('STARTED','20 sentence-centered retrievals')
    source=BASE/'validation_20/sample_20.json';queries=[{'id':x['id'],'claim':x['claim']} for x in json.loads(source.read_text(encoding='utf-8'))];results=[]
    pidx=sqlite3.connect('file:'+(BASE/'retrieval_v2/search.sqlite').as_posix()+'?mode=ro',uri=True);sidx=sqlite3.connect('file:'+(ROOT/'sentence_index.sqlite').as_posix()+'?mode=ro',uri=True)
    with v2.connect() as driver:
        with driver.session(database='neo4j') as session:
            for i,q in enumerate(queries,1):
                began=time.monotonic();result=retrieve_one(session,pidx,sidx,q['claim']);results.append({'id':q['id'],'claim':q['claim'],'retrieval':result});write(ROOT/'contexts'/f"{q['id']}.json",result['context']);log('PROGRESS','20 sentence-centered retrievals',i,20,claim_id=q['id'],seconds=round(time.monotonic()-began,3),characters=result['packing']['characters'],candidate_sentences=len(result['candidate_sentences']),final_sentences=len(result['context']['sentences']))
    pidx.close();sidx.close();write(ROOT/'blind_retrieval_20.json',{'status':'FROZEN','version':VERSION,'queries':results,'api_calls':0,'note':'Only question id/text used; no gold fields in retrieval inputs. 48k serialized Unicode characters per question.'})
    log('FINISHED','retrieval frozen before scoring',20,20,api_calls=0)
if __name__=='__main__':
    ROOT.mkdir(exist_ok=True);(ROOT/'contexts').mkdir(exist_ok=True)
    finished=threading.Event()
    def heartbeat():
        while not finished.wait(45):log('HEARTBEAT','index/retrieval in progress',api_calls=0)
    threading.Thread(target=heartbeat,daemon=True).start()
    try:run()
    except BaseException as e:log('FAILED','index/retrieval',error=str(e),exit_code=1);raise
    finally:finished.set()
