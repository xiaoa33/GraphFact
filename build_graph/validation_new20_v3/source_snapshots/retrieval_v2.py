"""Claim-independent local search index + audited Neo4j transition overlay.
No model/API credentials or gold labels are used in index construction or search.
"""
import collections,datetime,hashlib,json,math,re,sqlite3,sys,threading,time,unicodedata
from pathlib import Path
ROOT=Path(__file__).resolve().parent;BASE=ROOT.parent
sys.path[:0]=[str(BASE/'neo4j_local'),str(BASE/'neo4j_local'/'_vendor')]
from setup_local_neo4j import config,credentials,start
from neo4j import GraphDatabase
NAMESPACE='scifact_v1_2dad77882e';PATCH_DATASET=NAMESPACE+'_transition_v2'
STOP=set('the a an is are of in on for to and or with that by as from was were be been not no than at more less have has can do does it its these those this their which where into upon leads lead plays play major role depends responsible rates levels level generation effects effect associated contributes contribute'.split())
GENERIC={'human','humans','mice','mouse','patients','cells','cell','women','men','neurons','risk','protein','gene','cancer'}
def norm(text):
    s=unicodedata.normalize('NFKC',str(text or '')).lower()
    for old,new in [('β','beta'),('α','alpha'),('ε','epsilon'),('κ','kappa'),('γ','gamma')]:s=s.replace(old,new)
    s=re.sub(r'\binterleukin[\s‐‑–−-]*(\d+)\b',r'il\1',s)
    s=re.sub(r'\b(il|brca|apoe|cd|pd|pdl|tlr|irs|mapk|mkp|sod|nlrp|ampk)[\s‐‑–−-]+(\d+[a-z]?)\b',r'\1\2',s)
    s=re.sub(r'\bg(\d+)\s*/\s*m\b',r'g\1m',s)
    s=s.replace('leukaemia','leukemia').replace('signalling','signaling')
    s=re.sub(r'\batherosclerotic\b','atherosclerosis',s)
    return ' '.join(re.findall('[a-z0-9]+',s))
def compact(x):return json.dumps(x,ensure_ascii=False,separators=(',',':'))
def write(path,x):path.write_text(json.dumps(x,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
def log(event,phase,done=None,total=None,**kw):
    if done is not None and total:
        n=int(24*done/total);kw.update(completed=done,total=total,percent=round(done/total*100,2),bar='['+'#'*n+'.'*(24-n)+']')
    with (ROOT/'progress.log').open('a',encoding='utf-8') as f:f.write(compact({'time':datetime.datetime.now().astimezone().isoformat(timespec='seconds'),'event':event,'phase':phase,**kw})+'\n')
def refs(obj):
    out=set()
    if isinstance(obj,dict):
        for k,v in obj.items():
            if k=='entity_id' and isinstance(v,str):out.add(v)
            elif k in ('entity_ids','reference_entity_ids') and isinstance(v,list):out.update(v)
            else:out.update(refs(v))
    elif isinstance(obj,list):
        for v in obj:out.update(refs(v))
    return out
def connect():
    start();d=GraphDatabase.driver(config()['bolt_uri'],auth=('neo4j',credentials()))
    for i in range(120):
        try:d.verify_connectivity();return d
        except Exception:
            if i%20==0:log('WAITING','Neo4j initialization',elapsed_seconds=i*2)
            time.sleep(2)
    raise RuntimeError('Local Neo4j unavailable')
def prepare():
    ROOT.mkdir(exist_ok=True);log('STARTED','claim-independent index and structure',api_calls=0)
    src=BASE/'kg_ready'/'bundle'/'graph.sqlite';out=ROOT/'search.sqlite'
    if out.exists():
        info=json.loads((ROOT/'index_manifest.json').read_text(encoding='utf-8'));assert info['status']=='READY';log('REUSED','complete index');return
    db=sqlite3.connect('file:'+src.as_posix()+'?mode=ro',uri=True)
    papers={};entities=collections.defaultdict(dict);findings=collections.defaultdict(list);sentences=collections.defaultdict(dict)
    for i,(nid,label,payload) in enumerate(db.execute("SELECT id,label,props_json FROM nodes WHERE label IN ('Paper','SourceEntity','Finding','Sentence')"),1):
        p=json.loads(payload);doc=p['doc_id']
        if label=='Paper':papers[doc]=p
        elif label=='Sentence':sentences[doc][p['sentence_id']]=p['text']
        elif label=='SourceEntity':
            raw=json.loads(p['raw_json']);entities[doc][p['local_entity_id']]={'node_id':nid,'name':p['name'],'aliases':raw.get('aliases',[]),'raw':raw}
        else:findings[doc].append((nid,p,json.loads(p['raw_json'])))
        if i%10000==0:log('PROGRESS','read existing graph',i,171199)
    db.close();log('PROGRESS','read existing graph',171199,171199,papers=len(papers),findings=sum(map(len,findings.values())))
    # Conversion extraction is applied to ALL papers and requires exact, unambiguous
    # source-local entity names/aliases and a shared direct result sentence.
    transitions=[]
    for doc,items in findings.items():
        names=collections.defaultdict(set)
        for eid,e in entities[doc].items():
            for term in [e['name']]+e['aliases']:names[norm(term)].add(eid)
        for fid,p,raw in items:
            for group in [raw.get('subject',{}),raw.get('object',{})]:
                for member in group.get('members',[]):
                    text=member.get('state_text') or ''
                    match=re.match(r'(?i)^(?:converting|conversion of|converted)\s+(.+?)\s+(?:to|into)\s+(.+?)(?:\s+by\b.*)?[.]?$',text.strip())
                    if not match:continue
                    a,b=map(norm,match.groups())
                    if len(names[a])!=1 or len(names[b])!=1:continue
                    aid=next(iter(names[a]));bid=next(iter(names[b]));resultids=raw['evidence']['result_sentence_ids']
                    supporting=[sid for sid in resultids if ' '+a+' ' in ' '+norm(sentences[doc][sid])+' ' and ' '+b+' ' in ' '+norm(sentences[doc][sid])+' ']
                    if aid==bid or member.get('entity_id')!=aid or not supporting:continue
                    item={'finding_node_id':fid,'doc_id':doc,'finding_id':p['local_finding_id'],'from_source_node':entities[doc][aid]['node_id'],'to_source_node':entities[doc][bid]['node_id'],'from_name':entities[doc][aid]['name'],'to_name':entities[doc][bid]['name'],'state_text':text,'result_sentence_ids':supporting,'rule':'exact-local-entity conversion + direct-result co-mention','identity_assertion':False}
                    if item not in transitions:transitions.append(item)
    write(ROOT/'transition_patch.json',{'dataset':PATCH_DATASET,'transitions':transitions,'policy':'No new identities or claims. Existing entities only; original raw findings are immutable.'})
    temp=out.with_suffix('.building');index=sqlite3.connect(temp);index.execute('PRAGMA journal_mode=WAL');index.executescript('''
    CREATE TABLE papers(doc_id INTEGER PRIMARY KEY,title TEXT);
    CREATE VIRTUAL TABLE paper_fts USING fts5(doc_id UNINDEXED,title,abstract,facts,entities,tokenize='porter unicode61');
    CREATE TABLE finding_meta(fid TEXT PRIMARY KEY,doc_id INTEGER,local_id TEXT,raw_json TEXT);
    CREATE INDEX finding_doc ON finding_meta(doc_id);
    CREATE VIRTUAL TABLE finding_fts USING fts5(fid UNINDEXED,doc_id UNINDEXED,statement,evidence,entities,tokenize='porter unicode61');
    CREATE TABLE forms(form TEXT,doc_id INTEGER,source_id TEXT,PRIMARY KEY(form,source_id));
    CREATE INDEX forms_term ON forms(form);
    CREATE TABLE settings(key TEXT PRIMARY KEY,value TEXT);
    ''')
    additions=collections.defaultdict(set)
    for t in transitions:additions[t['finding_node_id']].update([t['from_source_node'].rsplit(':',1)[1],t['to_source_node'].rsplit(':',1)[1]])
    scientific=set();forms=0
    for i,doc in enumerate(sorted(papers),1):
        es=entities[doc];terms=[]
        for eid,e in es.items():
            for name in set([e['name']]+e['aliases']):
                form=norm(name)
                if not form:continue
                index.execute('INSERT OR IGNORE INTO forms VALUES(?,?,?)',(form,doc,e['node_id']));forms+=1;terms.append(form)
                scientific.update(t for t in form.split() if re.fullmatch(r'[a-z]+\d+[a-z0-9]*',t))
        title=papers[doc]['title'];abstract=' '.join(sentences[doc][sid] for sid in sorted(sentences[doc]));facts=' '.join(p['statement'] for _,p,_ in findings[doc])
        index.execute('INSERT INTO papers VALUES(?,?)',(doc,title));index.execute('INSERT INTO paper_fts VALUES(?,?,?,?,?)',(doc,norm(title),norm(abstract),norm(facts),' '.join(terms)))
        for fid,p,raw in findings[doc]:
            ids=refs(raw)|additions[fid];entitytext=' '.join(norm(v) for eid in ids if eid in es for v in [es[eid]['name']]+es[eid]['aliases'])
            ev=raw['evidence'];sids=set(ev['result_sentence_ids']+ev['context_sentence_ids']);evtext=' '.join(sentences[doc][sid] for sid in sorted(sids))
            index.execute('INSERT INTO finding_meta VALUES(?,?,?,?)',(fid,doc,p['local_finding_id'],compact(raw)))
            index.execute('INSERT INTO finding_fts VALUES(?,?,?,?,?)',(fid,doc,norm(p['statement']),norm(evtext),entitytext))
        if i%100==0:index.commit();log('PROGRESS','build local BM25 and entity-form index',i,len(papers))
    index.execute('INSERT INTO settings VALUES(?,?)',('scientific_atoms',compact(sorted(scientific))));index.execute('INSERT INTO settings VALUES(?,?)',('version','2.0'))
    index.commit();assert index.execute('PRAGMA integrity_check').fetchone()[0]=='ok';index.execute('PRAGMA wal_checkpoint(TRUNCATE)');index.close();temp.replace(out)
    write(ROOT/'index_manifest.json',{'status':'READY','version':'2.0','source':str(src),'papers':len(papers),'findings':sum(map(len,findings.values())),'source_local_forms_processed':forms,'scientific_atoms':len(scientific),'transition_records':len(transitions),'original_graph_modified':False,'api_calls':0,'rules':'atomic scientific identifiers; source-reported forms; local BM25 papers; paper-first Finding expansion; no gold features'})
    log('FINISHED','index prepared',5183,5183,transition_records=len(transitions),api_calls=0)
def apply_patch():
    patch=json.loads((ROOT/'transition_patch.json').read_text(encoding='utf-8'));rows=[]
    for t in patch['transitions']:
        for typ,target in [('TRANSITION_FROM',t['from_source_node']),('TRANSITION_TO',t['to_source_node'])]:
            ident=PATCH_DATASET+':'+hashlib.sha256((t['finding_node_id']+'|'+typ+'|'+target).encode()).hexdigest()[:24]
            rows.append({'id':ident,'source':t['finding_node_id'],'target':target,'type':typ,'props':{'dataset':PATCH_DATASET,'rule':t['rule'],'state_text':t['state_text'],'result_sentence_ids_json':compact(t['result_sentence_ids']),'identity_assertion':False}})
    with connect() as driver:
        with driver.session(database='neo4j') as s:
            for typ in ('TRANSITION_FROM','TRANSITION_TO'):
                batch=[r for r in rows if r['type']==typ]
                if batch:
                    count=s.execute_write(lambda tx:tx.run('UNWIND $rows AS row MATCH (f:Finding {id:row.source}) MATCH (e:SourceEntity {id:row.target}) MERGE (f)-[r:'+typ+' {id:row.id}]->(e) SET r += row.props RETURN count(r) AS n',rows=batch).single()['n']);assert count==len(batch)
            counts={r['type']:r['n'] for r in s.run('MATCH ()-[r]->() RETURN type(r) AS type,count(r) AS n')};base=json.loads((BASE/'kg_ready/bundle/manifest.json').read_text(encoding='utf-8'))['relationships']
            assert all(counts[k]==v for k,v in base.items());assert sum(counts.get(t,0) for t in ('TRANSITION_FROM','TRANSITION_TO'))==len(rows)
    write(ROOT/'neo4j_patch_status.json',{'status':'APPLIED','new_edges':len(rows),'base_relationship_counts_unchanged':True,'counts':counts,'dataset':PATCH_DATASET});write(ROOT/'transition_edges.json',rows);log('FINISHED','Neo4j transition extension',len(rows),len(rows) or 1)
def search(index,text):
    """The only per-question input is claim text. No labels, doc hints or gold IDs."""
    cleaned=norm(text);terms=list(dict.fromkeys(t for t in cleaned.split() if t not in STOP and len(t)>1));terms=terms[:50]
    if not terms:terms=['evidence']
    atoms=set(json.loads(index.execute("SELECT value FROM settings WHERE key='scientific_atoms'").fetchone()[0]));anchors=[t for t in terms if t in atoms]
    query=' OR '.join('"'+t+'"' for t in terms)
    # Exact scientific names boost relevance, but never exclude papers: aliases
    # can be incomplete, and a phenotype name can be paraphrased in the abstract.
    hits=index.execute('SELECT doc_id,-bm25(paper_fts,0,3,1,0.5,2) FROM paper_fts WHERE paper_fts MATCH ? ORDER BY bm25(paper_fts,0,3,1,0.5,2) LIMIT 200',(query,)).fetchall()
    if not hits:raise RuntimeError('No local search candidates')
    # Exact reported name/alias matches are additional recall hints, not SAME_AS.
    word=cleaned.split();matches={}
    for n in range(min(8,len(word)),0,-1):
        for at in range(len(word)-n+1):
            form=' '.join(word[at:at+n])
            if form in GENERIC or len(form)<3:continue
            rows=index.execute('SELECT DISTINCT doc_id FROM forms WHERE form=?',(form,)).fetchall()
            if rows and len(rows)<=500:matches[form]={r[0] for r in rows}
    escore=collections.defaultdict(float)
    for form,docs in matches.items():
        weight=len(form.split())*math.log(5184/(len(docs)+1))
        for doc in docs:escore[doc]+=weight
    maxlex=max(v for _,v in hits) or 1;maxentity=max(escore.values(),default=1) or 1
    anchor_docs=collections.Counter()
    for atom in anchors:
        for row in index.execute('SELECT doc_id FROM paper_fts WHERE paper_fts MATCH ?',('"'+atom+'"',)):anchor_docs[row[0]]+=1
    ranked=sorted([{'doc_id':doc,'score':v/maxlex+.4*escore[doc]/maxentity+.1*anchor_docs[doc]/max(1,len(anchors)),'lexical_score':v,'entity_match_score':escore[doc],'title':index.execute('SELECT title FROM papers WHERE doc_id=?',(doc,)).fetchone()[0]} for doc,v in hits],key=lambda p:(-p['score'],p['doc_id']))[:10]
    candidates={};fquery=' OR '.join('"'+t+'"' for t in terms)
    for paper in ranked:
        doc=paper['doc_id'];scored=dict(index.execute('SELECT fid,-bm25(finding_fts,0,0,3,1,2) FROM finding_fts WHERE finding_fts MATCH ? AND doc_id=?',(fquery,doc)).fetchall())
        allf=index.execute('SELECT fid,local_id FROM finding_meta WHERE doc_id=?',(doc,)).fetchall();candidates[doc]=sorted(allf,key=lambda p:(-scored.get(p[0],0),int(p[1][1:]) if p[1][1:].isdigit() else 0))
    chosen=[]
    # Equal initial Finding budget prevents the first few papers from crowding
    # out a relevant lower-ranked paper. Unused slots go to higher-ranked papers.
    for paper in ranked:chosen += [f[0] for f in candidates[paper['doc_id']][:5]]
    for paper in ranked:
        for fid,_ in candidates[paper['doc_id']][5:15]:
            if len(chosen)<50:chosen.append(fid)
    return {'query_text':text,'normalized_query':cleaned,'fts_query':query,'scientific_anchors':anchors,'matched_entity_forms':sorted(matches),'ranked_papers':[dict(p,rank=i+1) for i,p in enumerate(ranked)],'finding_node_ids':chosen,'gold_used_in_retrieval':False,'retrieval_inputs':['claim text']}
def expand(session,index,result):
    ids=result.pop('finding_node_ids');fs={}
    for r in session.run('MATCH (f:Finding) WHERE f.id IN $ids OPTIONAL MATCH (f)-[r:EVIDENCED_BY]->(s:Sentence) RETURN properties(f) AS f,collect({s:properties(s),roles:r.roles_json}) AS evidence',ids=ids):
        p=r['f'];raw=json.loads(p['raw_json']);fs[p['id']]={'id':p['id'],'doc_id':p['doc_id'],'finding_id':p['local_finding_id'],'statement':p['statement'],'direction':p['direction'],'polarity':p['polarity'],'relation_category':p['relation_category'],'origin':p.get('origin'),'evidence_basis':p.get('evidence_basis'),'structured_context':{k:raw.get(k) for k in ('subject','object','comparison','conditions','qualifiers')},'evidence':[{'doc_id':e['s']['doc_id'],'sentence_id':e['s']['sentence_id'],'text':e['s']['text'],'roles':json.loads(e['roles'])} for e in r['evidence'] if e['s']],'entities':[],'transitions':[]}
    for r in session.run('MATCH (f:Finding) WHERE f.id IN $ids MATCH (f)-[r:REFERENCES|TRANSITION_FROM|TRANSITION_TO]->(s:SourceEntity)-[:RESOLVES_TO]->(e:Entity) RETURN f.id AS fid,type(r) AS role,properties(s) AS source,properties(e) AS entity',ids=ids):
        e=r['entity'];f=fs[r['fid']];item={'entity_id':e['entity_id'],'name':e['name'],'type':e['entity_type'],'taxon':e.get('taxon')}
        if item not in f['entities']:f['entities'].append(item)
        if r['role'].startswith('TRANSITION_'):f['transitions'].append({'role':r['role'],'entity_id':e['entity_id'],'source_name':r['source']['name']})
    result['findings']=[fs[fid] for fid in ids];return result
def retrieve():
    log('STARTED','20 blind retrieval queries',0,20)
    # Build retrieval inputs from only id/text, before loading any evaluation fields.
    samples=json.loads((BASE/'validation_20/sample_20.json').read_text(encoding='utf-8'));queries=[{'id':c['id'],'claim':c['claim']} for c in samples]
    index=sqlite3.connect('file:'+(ROOT/'search.sqlite').as_posix()+'?mode=ro',uri=True);outputs=[]
    with connect() as driver:
        with driver.session(database='neo4j') as session:
            for i,c in enumerate(queries,1):
                result=expand(session,index,search(index,c['claim']));outputs.append({'id':c['id'],'claim':c['claim'],'retrieval':result});log('PROGRESS','20 blind retrieval queries',i,20)
    index.close();write(ROOT/'blind_retrieval_20.json',{'status':'FROZEN','version':'2.0','queries':outputs,'note':'No gold fields in this artifact. Search rules/index were built for the complete graph.'})
    # Gold is first used here, after ALL20 outputs have been frozen.
    baseline=json.loads((BASE/'validation_20/report.json').read_text(encoding='utf-8'));gold={c['id']:c for c in baseline['cases']};scored=[]
    for c in outputs:
        original=gold[c['id']];g=original['gold_evidence'];gd={int(d) for d in g};pairs={(int(d),sid) for d,es in g.items() for e in es for sid in e['sentences']};got={(e['doc_id'],e['sentence_id']) for f in c['retrieval']['findings'] for e in f['evidence']};papers=[p['doc_id'] for p in c['retrieval']['ranked_papers']]
        scored.append({**c,'gold_label':original['gold_label'],'gold_evidence':g,'paper_hit_at_1':bool(gd&set(papers[:1])) if g else None,'paper_hit_at_5':bool(gd&set(papers[:5])) if g else None,'paper_hit_at_10':bool(gd&set(papers)) if g else None,'finding_evidence_hit':bool(pairs&got) if g else None,'finding_evidence_complete':pairs<=got if g else None,'finding_gold_sentences_hit':len(pairs&got),'gold_sentence_count':len(pairs),'review_status':original.get('review_status'),'review_note':original.get('review_note')})
    evidence=[c for c in scored if c['gold_evidence']];summary={k:sum(c[k] for c in evidence) for k in ('paper_hit_at_1','paper_hit_at_5','paper_hit_at_10','finding_evidence_hit','finding_evidence_complete','finding_gold_sentences_hit','gold_sentence_count')}
    write(ROOT/'retrieval_report.json',{'status':'COMPLETED','cases':scored,'summary':summary,'api_calls':0,'limit_papers':10,'limit_findings':50});log('FINISHED','retrieval and post-hoc scoring',20,20,summary=summary)
if __name__=='__main__':
    mode=sys.argv[1] if len(sys.argv)>1 else 'all'
    if mode in ('prepare','all'):prepare()
    if mode in ('apply','all'):apply_patch()
    if mode in ('retrieve','all'):retrieve()
