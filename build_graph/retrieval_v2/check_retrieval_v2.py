"""Meaningful local regression checks, no gold-dependent retrieval changes."""
import hashlib,json,sqlite3,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parent;BASE=ROOT.parent
import retrieval_v2 as r
assert r.norm('IL-6')==r.norm('interleukin 6')=='il6'
assert r.norm('IL-18')=='il18' and r.norm('IL-6')!=r.norm('IL-18')
assert r.norm('BRCA 1')==r.norm('BRCA1')=='brca1'
assert r.norm('leukaemia signalling')=='leukemia signaling'
report=json.loads((ROOT/'retrieval_report.json').read_text(encoding='utf-8'));frozen=json.loads((ROOT/'blind_retrieval_20.json').read_text(encoding='utf-8'));baseline=json.loads((BASE/'validation_20/report.json').read_text(encoding='utf-8'));samples=json.loads((BASE/'validation_20/sample_20.json').read_text(encoding='utf-8'))
assert len(report['cases'])==len(frozen['queries'])==20
assert [(c['id'],c['claim']) for c in report['cases']]==[(c['id'],c['claim']) for c in samples]
assert all(set(c)=={'id','claim','retrieval'} for c in frozen['queries'])
dbp=BASE/'kg_ready/bundle/graph.sqlite';db=sqlite3.connect('file:'+dbp.as_posix()+'?mode=ro',uri=True);seen=set();checked=0
for c in frozen['queries']:
    result=c['retrieval'];assert result['gold_used_in_retrieval'] is False and result['retrieval_inputs']==['claim text'];assert len(result['findings'])<=50 and len(result['ranked_papers'])<=10
    docs={p['doc_id'] for p in result['ranked_papers']}
    for f in result['findings']:
        assert f['doc_id'] in docs
        for e in f['evidence']:
            key=(e['doc_id'],e['sentence_id'])
            if key not in seen:
                actual=json.loads(db.execute('SELECT props_json FROM nodes WHERE id=?',(f'{r.NAMESPACE}:S:{key[0]}:{key[1]}',)).fetchone()[0]);assert actual['text']==e['text'];seen.add(key)
            checked+=1
    assert len({f['id'] for f in result['findings']})==len(result['findings'])
patch=json.loads((ROOT/'transition_patch.json').read_text(encoding='utf-8'))
for p in patch['transitions']:
    source=json.loads(db.execute('SELECT props_json FROM nodes WHERE id=?',(p['finding_node_id'],)).fetchone()[0]);raw=json.loads(source['raw_json']);assert all(sid in raw['evidence']['result_sentence_ids'] for sid in p['result_sentence_ids'])
    assert p['from_source_node']!=p['to_source_node'];assert db.execute('SELECT count(*) FROM nodes WHERE id IN (?,?)',(p['from_source_node'],p['to_source_node'])).fetchone()[0]==2
status=json.loads((ROOT/'neo4j_patch_status.json').read_text(encoding='utf-8'));assert status['status']=='APPLIED' and status['base_relationship_counts_unchanged']
result={'status':'PASSED','claim_count':20,'scientific_identifier_normalization':'PASSED; IL6 and IL18 remain distinct','frozen_retrieval_contains_no_gold':True,'unique_evidence_sentences_checked_against_original_graph':len(seen),'evidence_links_checked':checked,'transition_count':len(patch['transitions']),'neo4j_base_counts_unchanged':True,'retrieval_summary':report['summary'],'retrieval_code_sha256':hashlib.sha256((ROOT/'retrieval_v2.py').read_bytes()).hexdigest()}
(ROOT/'checks.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf-8');print(json.dumps(result,ensure_ascii=False))
