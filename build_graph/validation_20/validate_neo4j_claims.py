"""20 fixed training claims; blind lexical retrieval, then gold-only scoring.

No LLM, embeddings, remote endpoint, cited doc hints or gold evidence in retrieval.
"""
import collections,datetime,json,random,sys,time,threading
from pathlib import Path
ROOT=Path(__file__).resolve().parent
RUNTIME=ROOT.parent/'neo4j_local';sys.path[:0]=[str(RUNTIME),str(RUNTIME/'_vendor')]
from neo4j import GraphDatabase
from setup_local_neo4j import config,credentials,start
from graph_service import fulltext
ROOT.mkdir(exist_ok=True)
def log(event,**kw):
    with (ROOT/'progress.log').open('a',encoding='utf-8') as f:f.write(json.dumps({'time':datetime.datetime.now().astimezone().isoformat(timespec='seconds'),'event':event,**kw},ensure_ascii=False)+'\n')
def write(name,obj):
    path=ROOT/name;temp=path.with_suffix(path.suffix+'.tmp');temp.write_text(json.dumps(obj,ensure_ascii=False,indent=2)+'\n',encoding='utf-8');temp.replace(path)
def label(c):return next((e['label'] for es in c['evidence'].values() for e in es),'NOINFO')
def select():
    path=ROOT/'sample_20.json'
    if path.exists():return json.loads(path.read_text(encoding='utf-8'))
    claims=[json.loads(l) for l in (ROOT.parent.parent/'raw_data'/'data'/'claims_train.jsonl').read_text(encoding='utf-8').splitlines()]
    rng=random.Random(20261221);groups={k:[c for c in claims if label(c)==k] for k in ('SUPPORT','CONTRADICT','NOINFO')}
    selected=sorted(sum([rng.sample(groups[k],n) for k,n in [('SUPPORT',8),('CONTRADICT',8),('NOINFO',4)]],[]),key=lambda c:c['id']);write('sample_20.json',selected);return selected
def retrieve(session,text):
    # The only per-claim input is text. This function cannot access gold fields.
    q=fulltext(text);rank=collections.defaultdict(float);sentences={};findings={}
    sh=list(session.run("CALL db.index.fulltext.queryNodes('sentence_text',$q,{limit:100}) YIELD node,score RETURN node.id AS id,properties(node) AS props,score ORDER BY score DESC",q=q))
    fh=list(session.run("CALL db.index.fulltext.queryNodes('finding_text',$q,{limit:100}) YIELD node,score RETURN node.id AS id,properties(node) AS props,score ORDER BY score DESC",q=q))
    # Max score per paper per modality; this avoids privileging long abstracts.
    for hits,weight,dest in [(sh,1.0,sentences),(fh,1.0,findings)]:
        maxscore=hits[0]['score'] if hits else 1;perdoc={}
        for h in hits:
            p=h['props'];doc=p['doc_id'];v=h['score']/maxscore;perdoc[doc]=max(perdoc.get(doc,0),v);dest[h['id']]={'id':h['id'],**dict(p),'search_score':h['score']}
        for d,v in perdoc.items():rank[d]+=weight*v
    doc_ids=[d for d,v in sorted(rank.items(),key=lambda x:(-x[1],x[0]))[:10]]
    # Graph expansion: retrieve actual evidence and entity paths for finding hits.
    ids=[h['id'] for h in fh if h['props']['doc_id'] in doc_ids][:50]
    expanded=[]
    rows=session.run('MATCH (f:Finding) WHERE f.id IN $ids OPTIONAL MATCH (f)-[r:EVIDENCED_BY]->(s:Sentence) RETURN f.id AS id,collect({sentence:properties(s),roles:r.roles_json}) AS evidence',ids=ids)
    evidences={r['id']:[{'doc_id':e['sentence']['doc_id'],'sentence_id':e['sentence']['sentence_id'],'text':e['sentence']['text'],'roles':json.loads(e['roles'])} for e in r['evidence'] if e['sentence']] for r in rows}
    entityrows=session.run('MATCH (f:Finding) WHERE f.id IN $ids OPTIONAL MATCH (f)-[:REFERENCES]->(r:SourceEntity)-[:RESOLVES_TO]->(e:Entity) RETURN f.id AS id,collect(DISTINCT {entity_id:e.entity_id,name:e.name,type:e.entity_type,taxon:e.taxon}) AS entities',ids=ids)
    entities={r['id']:[e for e in r['entities'] if e['entity_id']] for r in entityrows}
    for fid in ids:
        p=findings[fid];expanded.append({'id':fid,'doc_id':p['doc_id'],'finding_id':p['local_finding_id'],'statement':p['statement'],'direction':p['direction'],'polarity':p['polarity'],'relation_category':p['relation_category'],'evidence':evidences.get(fid,[]),'entities':entities.get(fid,[])})
    titles={r['doc_id']:r['title'] for r in session.run('MATCH (p:Paper) WHERE p.doc_id IN $ids RETURN p.doc_id AS doc_id,p.title AS title',ids=doc_ids)}
    return {'query_text':text,'lucene_query':q,'ranked_papers':[{'rank':i+1,'doc_id':d,'score':rank[d],'title':titles.get(d)} for i,d in enumerate(doc_ids)],'findings':expanded,'direct_sentence_hits':[v for v in sentences.values() if v['doc_id'] in doc_ids],'retrieval_inputs':['claim text'],'gold_used_in_retrieval':False}
def score(c,result):
    gold=c['evidence'];gold_docs={int(d) for d in gold};ranked=[p['doc_id'] for p in result['ranked_papers']];gold_pairs={(int(d),sid) for d,es in gold.items() for e in es for sid in e['sentences']}
    got={(e['doc_id'],e['sentence_id']) for f in result['findings'] for e in f['evidence']};direct={(e['doc_id'],e['sentence_id']) for e in result['direct_sentence_hits']}
    return {'id':c['id'],'claim':c['claim'],'gold_label':label(c),'gold_evidence':gold,'paper_hit_at_1':bool(gold_docs&set(ranked[:1])) if gold else None,'paper_hit_at_5':bool(gold_docs&set(ranked[:5])) if gold else None,'paper_hit_at_10':bool(gold_docs&set(ranked)) if gold else None,'finding_evidence_hit':bool(gold_pairs&got) if gold else None,'finding_evidence_complete':gold_pairs<=got if gold else None,'gold_sentence_count':len(gold_pairs),'finding_gold_sentences_hit':len(gold_pairs&got),'direct_sentence_gold_hits':len(gold_pairs&direct),'retrieval':result,'truth_prediction':None,'note':'No automatic truth label; NOINFO is not inferred from a retrieval miss.'}
def main():
    log('STARTED',total=20,api_calls=0,phase='fixed sample and Neo4j indexes');sample=select()
    start()
    with GraphDatabase.driver(config()['bolt_uri'],auth=('neo4j',credentials())) as driver:
        for attempt in range(120):
            try:driver.verify_connectivity();break
            except Exception:
                if attempt%20==0:log('DATABASE_INITIALIZING',elapsed_seconds=attempt*2)
                time.sleep(2)
        else:raise RuntimeError('Neo4j startup timeout')
        with driver.session(database='neo4j') as s:
            for name,label_,field in [('finding_text','Finding','statement'),('sentence_text','Sentence','text')]:
                s.run(f"CREATE FULLTEXT INDEX {name} IF NOT EXISTS FOR (n:{label_}) ON EACH [n.{field}] OPTIONS {{indexConfig: {{`fulltext.analyzer`: 'english'}}}}").consume()
            s.run('CALL db.awaitIndexes(300)').consume();log('INDEXES_READY')
            cases=[]
            for i,c in enumerate(sample):
                result=retrieve(s,c['claim']);case=score(c,result);cases.append(case);write(f"case_{c['id']}.json",case);log('PROGRESS',phase='blind graph retrieval and gold scoring',completed=i+1,total=20,percent=(i+1)*5,paper_hit_at_10=case['paper_hit_at_10'],finding_evidence_hit=case['finding_evidence_hit'])
            node_counts={r['label']:r['n'] for r in s.run('MATCH (n:KGNode) UNWIND [l IN labels(n) WHERE l<>"KGNode"] AS label RETURN label,count(*) AS n')}
            edge_counts={r['type']:r['n'] for r in s.run('MATCH ()-[r]->() RETURN type(r) AS type,count(*) AS n')}
            manifest=json.loads((ROOT.parent/'kg_ready'/'bundle'/'manifest.json').read_text(encoding='utf-8'));assert node_counts==manifest['nodes'];assert edge_counts==manifest['relationships']
            graphchecks={'status':'PASSED','node_counts':node_counts,'relationship_counts':edge_counts,'namespace':manifest['namespace']}
            orphan=s.run('MATCH (f:Finding) WHERE NOT (f)-[:EVIDENCED_BY]->(:Sentence) RETURN count(f) AS n').single()['n'];graphchecks['findings_without_evidence']=orphan
            write('neo4j_integrity.json',graphchecks)
    evidence=[c for c in cases if c['gold_label']!='NOINFO'];summary={'total_claims':20,'evidence_claims':len(evidence),'noinfo_claims':20-len(evidence),'paper_hit_at_1':sum(c['paper_hit_at_1'] for c in evidence),'paper_hit_at_5':sum(c['paper_hit_at_5'] for c in evidence),'paper_hit_at_10':sum(c['paper_hit_at_10'] for c in evidence),'finding_evidence_claim_hits':sum(c['finding_evidence_hit'] for c in evidence),'finding_evidence_complete_claims':sum(c['finding_evidence_complete'] for c in evidence),'gold_sentence_count':sum(c['gold_sentence_count'] for c in evidence),'finding_gold_sentences_hit':sum(c['finding_gold_sentences_hit'] for c in evidence),'api_calls':0}
    report={'status':'COMPLETED','sample_seed':20261221,'source':'claims_train.jsonl','method':'English-analyzed fulltext over Finding/Sentence in Neo4j; max-score-per-paper fusion; top10 papers; expand top50 Finding hits through EVIDENCED_BY and REFERENCES/RESOLVES_TO','limitations':['20 training examples are a functionality smoke test, not an unbiased benchmark estimate.','Lexical retrieval plus explicit graph traversal; no semantic entailment classifier.','Gold used for stratified sampling and scoring only; cited documents are never retrieval filters.','Finding evidence hit includes result and context evidence roles; see per-case roles.','NOINFO does not mean a false claim.'],'summary':summary,'integrity':graphchecks,'cases':cases}
    write('report.json',report)
    lines=['# Neo4j：20条命题初步验证','','零大模型API调用。检索输入仅为命题文本；标准出处、证据和标签不进入检索函数。固定随机种子20261221，从训练集分层抽样：8支持、8反驳、4无信息。','',f"16条有标准证据的命题：论文命中@1={summary['paper_hit_at_1']}/16，@5={summary['paper_hit_at_5']}/16，@10={summary['paper_hit_at_10']}/16；通过研究发现→EVIDENCED_BY命中证据的命题{summary['finding_evidence_claim_hits']}/16，全部标准句覆盖{summary['finding_evidence_complete_claims']}/16。",'',f"全库校验：{sum(node_counts.values())}节点，{sum(edge_counts.values())}关系，各类型计数均与导入清单一致；无证据关联的发现{orphan}条。",'','这只能证明图谱存储、检索和证据回溯可运行，不是命题真伪准确率。NOINFO四条不计入有标准证据的召回分母。未命中如实保留，不按正确答案补检索。','']
    for c in cases:
        lines+= [f"## 命题{c['id']} · {c['gold_label']}",c['claim'],'',f"前10论文命中：{c['paper_hit_at_10']}；发现关联证据命中：{c['finding_evidence_hit']}；标准句命中{c['finding_gold_sentences_hit']}/{c['gold_sentence_count']}。",'','检索前3论文：'+', '.join(str(p['doc_id']) for p in c['retrieval']['ranked_papers'][:3]),'']
        gold={(int(d),sid) for d,es in c['gold_evidence'].items() for e in es for sid in e['sentences']};example=next((f for f in c['retrieval']['findings'] if any((e['doc_id'],e['sentence_id']) in gold for e in f['evidence'])),next(iter(c['retrieval']['findings']),None))
        if example:
            lines+=[f"图谱发现：论文{example['doc_id']} / {example['finding_id']}：{example['statement']}",f"方向={example['direction']}；极性={example['polarity']}",'实体：'+', '.join(e['name'] for e in example['entities']),'']
            for e in example['evidence']:lines+=[f"原文句{e['sentence_id']}（0起始，{','.join(e['roles'])}）：{e['text']}"]
            lines+=['']
    (ROOT/'README.md').write_text('\n'.join(lines)+'\n',encoding='utf-8');log('FINISHED',exit_code=0,**summary);print(json.dumps(summary))
if __name__=='__main__':
    finished=threading.Event()
    def heartbeat():
        while not finished.wait(45):log('HEARTBEAT',phase='database/index initialization or claim validation')
    threading.Thread(target=heartbeat,daemon=True).start()
    try:main()
    except BaseException as e:log('FAILED',exit_code=1,error=str(e));raise
    finally:finished.set()
