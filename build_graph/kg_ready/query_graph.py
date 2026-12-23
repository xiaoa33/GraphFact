"""Query prepared SQLite graph without Neo4j, embeddings or a model API."""
import argparse,json,sqlite3
from pathlib import Path
def query(path,text,limit,doc_id=None,entity_type=None):
    db=sqlite3.connect('file:'+path.resolve().as_posix()+'?mode=ro',uri=True)
    term=' '.join(text.casefold().split())
    hits=db.execute('SELECT DISTINCT source_id,entity_id,is_primary FROM lexical_index WHERE term=? ORDER BY is_primary DESC',(term,)).fetchall()
    filtered=[]
    for hit in hits:
        p=json.loads(db.execute('SELECT props_json FROM nodes WHERE id=?',(hit[0],)).fetchone()[0])
        if doc_id is not None and p['doc_id']!=doc_id:continue
        if entity_type is not None and p['resolved_type']!=entity_type:continue
        filtered.append(hit)
    hits=filtered
    # Lookup hits are candidates; reported aliases do not assert entity equivalence.
    findings={}
    for source,entity,is_primary in hits:
        for fid,payload in db.execute("SELECT n.id,n.props_json FROM edges e JOIN nodes n ON n.id=e.source WHERE e.target=? AND e.type='REFERENCES' AND n.label='Finding'",(source,)):
            item=findings.setdefault(fid,{'properties':json.loads(payload),'matched_source_entity_ids':set(),'primary_matches':0})
            item['matched_source_entity_ids'].add(source);item['primary_matches']+=is_primary
    ranked=sorted(findings.items(),key=lambda kv:(-kv[1]['primary_matches'],kv[0]))[:limit]
    result=[]
    for fid,item in ranked:
        p=item['properties'];evidence=[]
        for sid,sp,ep in db.execute("SELECT n.id,n.props_json,e.props_json FROM edges e JOIN nodes n ON n.id=e.target WHERE e.source=? AND e.type='EVIDENCED_BY'",(fid,)):
            evidence.append({**json.loads(sp),'roles':json.loads(json.loads(ep)['roles_json'])})
        result.append({'doc_id':p['doc_id'],'finding_id':p['local_finding_id'],'statement':p['statement'],'relation_category':p['relation_category'],'direction':p['direction'],'polarity':p['polarity'],'finding':json.loads(p['raw_json']),'evidence':evidence})
    db.close();return {'query':text,'doc_id_filter':doc_id,'entity_type_filter':entity_type,'matched_source_records':len({h[0] for h in hits}),'matching_findings':len(findings),'returned':len(result),'api_calls':0,'note':'Lexical candidate retrieval only; no fact-verification label is assigned. A document-filtered example tests connectivity, not autonomous retrieval.','results':result}
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--db',type=Path,default=Path(__file__).resolve().parent/'bundle'/'graph.sqlite');p.add_argument('--text',required=True);p.add_argument('--limit',type=int,default=5);p.add_argument('--doc-id',type=int);p.add_argument('--entity-type');p.add_argument('--output',type=Path);a=p.parse_args();assert 1<=a.limit<=50;r=query(a.db,a.text,a.limit,a.doc_id,a.entity_type);t=json.dumps(r,ensure_ascii=False,indent=2)
    if a.output:a.output.write_text(t+'\n',encoding='utf-8')
    else:print(t)
