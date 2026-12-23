"""Import an already-extracted graph. Default is offline validation, not a write."""
import argparse,collections,csv,datetime,getpass,json,os,time
from pathlib import Path
csv.field_size_limit(32*1024*1024)
LABELS={'Paper','Sentence','Entity','SourceEntity','LexicalForm','Finding','ParticipantGroup','AlignmentCandidate'}
TYPES={'HAS_SENTENCE','RESOLVES_TO','HAS_SOURCE_ENTITY','MENTIONED_IN','HAS_FORM','HAS_FINDING','HAS_SUBJECT','HAS_OBJECT','HAS_MEMBER','REFERENCES','EVIDENCED_BY','HAS_CANDIDATE'}
def rows(path):
    with path.open(encoding='utf-8',newline='') as f:
        for r in csv.DictReader(f):yield r
def properties(text):
    p=json.loads(text)
    if not isinstance(p,dict) or not all(v is None or isinstance(v,(str,int,float,bool)) for v in p.values()):raise ValueError('Unsupported Neo4j property value')
    return p
def validate(bundle):
    manifest=json.loads((bundle/'manifest.json').read_text(encoding='utf-8'));ids=set();relations=set();nc=collections.Counter();ec=collections.Counter()
    for r in rows(bundle/'nodes.csv'):
        assert r['label'] in LABELS and r['id'] not in ids
        p=properties(r['properties_json']);assert p['dataset']==manifest['namespace'];ids.add(r['id']);nc[r['label']]+=1
    for r in rows(bundle/'relationships.csv'):
        assert r['type'] in TYPES and r['id'] not in relations and r['source'] in ids and r['target'] in ids
        properties(r['properties_json']);relations.add(r['id']);ec[r['type']]+=1
    assert dict(nc)==manifest['nodes'] and dict(ec)==manifest['relationships']
    return manifest,{'status':'PASSED','mode':'offline dry-run','nodes':len(ids),'relationships':len(relations),'labels':dict(nc),'relationship_types':dict(ec),'api_calls':0,'database_writes':0}
def main(a):
    bundle=a.bundle.resolve();manifest,report=validate(bundle)
    if not a.execute:
        (bundle.parent/'neo4j_dry_run.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8');print(json.dumps(report,ensure_ascii=False));return
    if not a.uri or not a.user or not a.database:raise ValueError('--execute requires explicit --uri, --user and --database')
    from neo4j import GraphDatabase
    password=os.environ.get('NEO4J_PASSWORD') or getpass.getpass('Neo4j password (not saved): ')
    started=time.monotonic();log_path=bundle.parent/'neo4j_import_progress.log'
    def log(event,**kw):
        with log_path.open('a',encoding='utf-8') as f:f.write(json.dumps({'time':datetime.datetime.now().astimezone().isoformat(timespec='seconds'),'event':event,**kw},ensure_ascii=False)+'\n')
    log('STARTED',database=a.database,uri=a.uri,api_calls=0)
    try:
        with GraphDatabase.driver(a.uri,auth=(a.user,password)) as driver:
            driver.verify_connectivity()
            with driver.session(database=a.database) as session:
                session.run('CREATE CONSTRAINT scifact_kg_id IF NOT EXISTS FOR (n:KGNode) REQUIRE n.id IS UNIQUE').consume()
                for file,category,total in [('nodes.csv','nodes',manifest['total_nodes']),('relationships.csv','relationships',manifest['total_relationships'])]:
                    buffers=collections.defaultdict(list);done=0;last=time.monotonic()
                    def commit(kind,batch):
                        if category=='nodes':
                            query='UNWIND $rows AS row MERGE (n:KGNode {id: row.id}) SET n:'+kind+' SET n += row.props RETURN count(n) AS processed'
                        else:
                            query='UNWIND $rows AS row MATCH (a:KGNode {id: row.source}) MATCH (b:KGNode {id: row.target}) MERGE (a)-[r:'+kind+' {id: row.id}]->(b) SET r += row.props RETURN count(r) AS processed'
                        def transaction(tx):
                            record=tx.run(query,rows=batch).single()
                            if record is None or record['processed']!=len(batch):raise RuntimeError('Missing endpoints or incorrect batch count; transaction rolled back')
                            return record['processed']
                        return session.execute_write(transaction)
                    for r in rows(bundle/file):
                        kind=r['label'] if category=='nodes' else r['type'];payload={'id':r['id'],'props':properties(r['properties_json'])}
                        if category=='relationships':payload.update({'source':r['source'],'target':r['target']});payload['props']['dataset']=manifest['namespace']
                        buffers[kind].append(payload)
                        if len(buffers[kind])>=a.batch_size:
                            done+=commit(kind,buffers.pop(kind));log('PROGRESS',stage=category,completed=done,total=total,percent=round(100*done/total,2));last=time.monotonic()
                        elif time.monotonic()-last>=45:
                            log('HEARTBEAT',stage=category,completed=done,total=total);last=time.monotonic()
                    for kind,batch in buffers.items():done+=commit(kind,batch);log('PROGRESS',stage=category,completed=done,total=total,percent=round(100*done/total,2))
                count_nodes=session.run('MATCH (n:KGNode {dataset:$dataset}) RETURN count(n) AS n',dataset=manifest['namespace']).single()['n']
                count_edges=session.run('MATCH ()-[r]->() WHERE r.dataset=$dataset RETURN count(r) AS n',dataset=manifest['namespace']).single()['n']
                assert count_nodes==manifest['total_nodes'] and count_edges==manifest['total_relationships']
        log('FINISHED',exit_code=0,nodes=count_nodes,relationships=count_edges,elapsed_seconds=round(time.monotonic()-started,2),api_calls=0)
    except BaseException as e:log('FAILED',exit_code=1,error=str(e));raise
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--bundle',type=Path,default=Path(__file__).resolve().parent/'bundle');p.add_argument('--execute',action='store_true');p.add_argument('--uri');p.add_argument('--user');p.add_argument('--database');p.add_argument('--batch-size',type=int,default=1000);a=p.parse_args();assert 1<=a.batch_size<=5000;main(a)
