"""Independently compare exported graph with every original annotation."""
import collections,csv,datetime,json,sqlite3,time
from pathlib import Path
root=Path(__file__).resolve().parent;bundle=root/'bundle';build=root.parent
manifest=json.loads((bundle/'manifest.json').read_text(encoding='utf-8'));ns=manifest['namespace']
db=sqlite3.connect('file:'+ (bundle/'graph.sqlite').resolve().as_posix()+'?mode=ro',uri=True)
def node(kind,key):
    row=db.execute('SELECT props_json FROM nodes WHERE id=?',(ns+':'+kind+':'+str(key),)).fetchone();assert row is not None,(kind,key);return json.loads(row[0])
def log(event,**kw):
    with (root/'progress.log').open('a',encoding='utf-8') as f:f.write(json.dumps({'time':datetime.datetime.now().astimezone().isoformat(timespec='seconds'),'phase':'INDEPENDENT_SOURCE_VERIFICATION','event':event,**kw},ensure_ascii=False)+'\n')
log('STARTED',api_calls=0,total_documents=5183)
ann=build/'annotation'/'runs'/'20261219_204942_gpt61sol_v1'/'annotations.jsonl'
docs=entities=findings=groups=0
with ann.open(encoding='utf-8') as f:
    for line in f:
        d=json.loads(line);did=d['doc_id'];docs+=1
        paper=node('P',did)
        assert paper['schema_version']==d['schema_version'] and paper['extraction_status']==d['extraction_status']
        assert json.loads(paper['document_assessment_json'])==d['document_assessment']
        for e in d['entities']:
            saved=node('R',f"{did}:{e['entity_id']}");assert json.loads(saved['raw_json'])==e;entities+=1
        for finding in d['findings']:
            fid=f"{did}:{finding['finding_id']}";saved=node('F',fid);assert json.loads(saved['raw_json'])==finding;findings+=1
            for side in ['subject','object']:
                assert json.loads(node('G',fid+':'+side)['raw_json'])==finding[side];groups+=1
                actual=db.execute("SELECT e.props_json,n.props_json FROM edges e JOIN nodes n ON n.id=e.target WHERE e.source=? AND e.type='HAS_MEMBER'",(ns+':G:'+fid+':'+side,)).fetchall()
                assert len(actual)==len(finding[side]['members'])
                for props,source in actual:
                    p=json.loads(props);se=json.loads(source);member=finding[side]['members'][p['member_index']]
                    assert se['source_uid']==f"{did}:{member['entity_id']}"
                    assert all(p[k]==member[k] for k in ['aspect','operation','state_text'])
            expected=collections.defaultdict(list)
            for role,ids in finding['evidence'].items():
                for sid in ids:expected[sid].append(role)
            actual=db.execute("SELECT e.props_json,n.props_json FROM edges e JOIN nodes n ON n.id=e.target WHERE e.source=? AND e.type='EVIDENCED_BY'",(ns+':F:'+fid,)).fetchall()
            assert len(actual)==len(expected)
            for props,sentence in actual:
                e=json.loads(props);s=json.loads(sentence);assert s['doc_id']==did
                assert sorted(json.loads(e['roles_json']))==sorted(expected[s['sentence_id']])
        if docs%100==0:log('PROGRESS',completed=docs,total=5183,percent=round(100*docs/5183,2))
assert (docs,entities,findings,groups)==(5183,71789,48275,96550)
sentences=0
for d in map(json.loads,(build/'annotation'/'data'/'corpus.jsonl').open(encoding='utf-8')):
    assert node('P',d['doc_id'])['title']==d['title']
    for sid,text in enumerate(d['abstract']):assert node('S',f"{d['doc_id']}:{sid}")['text']==text;sentences+=1
assert sentences==45952
assert not db.execute('PRAGMA foreign_key_check').fetchall()
actual_nodes=dict(db.execute('SELECT label,count(*) FROM nodes GROUP BY label'));actual_edges=dict(db.execute('SELECT type,count(*) FROM edges GROUP BY type'))
assert actual_nodes==manifest['nodes'] and actual_edges==manifest['relationships']
assert 'SAME_AS' not in actual_edges
report={'status':'PASSED','api_calls':0,'documents_verified':docs,'original_source_entities_verified':entities,'original_findings_verified':findings,'participant_groups_verified':groups,'original_sentences_verified':sentences,'node_count':sum(actual_nodes.values()),'relationship_count':sum(actual_edges.values()),'checks':['Every original entity JSON preserved exactly','Every original finding JSON preserved exactly','All subject/object members, operations and joint combinations preserved','All evidence IDs and result/context roles preserved','All original titles and sentence texts preserved','Foreign keys resolve; namespace counts match','No unverified SAME_AS relationship']}
(root/'source_verification.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8');log('FINISHED',exit_code=0,**report);db.close();print(json.dumps(report,ensure_ascii=False))
