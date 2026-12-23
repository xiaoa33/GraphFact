import collections,csv,hashlib,json
from pathlib import Path
root=Path(__file__).resolve().parent
result=root/'results'
load=lambda p:json.loads(p.read_text(encoding='utf-8'))
summary=load(result/'summary.json')
raw=[json.loads(l) for l in (result/'entities_raw.jsonl').open(encoding='utf-8')]
entities=[json.loads(l) for l in (result/'entities.jsonl').open(encoding='utf-8')]
source={e['source_uid']:e for e in raw};target={e['entity_id']:e for e in entities}
assert len(source)==len(raw)==summary['raw_entities']
assert len(target)==len(entities)==summary['aggregated_entities']
flat=[]
for e in entities:
    members=[source[uid] for uid in e['source_uids']];flat.extend(e['source_uids'])
    assert len(members)==e['source_count']
    assert len({m['doc_id'] for m in members})==e['document_count']
    assert {m['type'] for m in members}=={e['type']}
    assert all(m['merge_scope']==e['merge_scope'] for m in members)
    if e['merge_scope'][0]!='SHARED':assert e['document_count']==1
assert len(flat)==len(set(flat))==len(raw) and set(flat)==set(source)
with (result/'entity_mapping.csv').open(encoding='utf-8-sig',newline='') as f:rows=list(csv.DictReader(f))
mapping={row['source_uid']:row['global_entity_id'] for row in rows}
assert len(rows)==len(mapping)==len(raw)
assert set(mapping)==set(source) and set(mapping.values())==set(target)
assert all(uid in target[gid]['source_uids'] for uid,gid in mapping.items())
seen=set()
with (result/'finding_entity_links.csv').open(encoding='utf-8-sig',newline='') as f:
    for row in csv.DictReader(f):
        uid=row['source_uid'];assert mapping[uid]==row['global_entity_id']
        assert int(row['doc_id'])==source[uid]['doc_id'] and row['finding_id'] in source[uid]['finding_ids']
        triple=(row['doc_id'],row['finding_id'],uid);assert triple not in seen;seen.add(triple)
assert len(seen)==summary['finding_entity_links']==sum(len(e['finding_ids']) for e in raw)
candidates=[json.loads(l) for l in (result/'candidate_groups.jsonl').open(encoding='utf-8')]
assert len(candidates)==summary['candidate_groups']
for c in candidates:assert len(c['entity_ids'])==len(set(c['entity_ids']))==c['entity_count'] and set(c['entity_ids'])<=set(target)
report={'status':'PASSED','source_records':len(raw),'aggregated_entities':len(entities),'mapping_rows':len(rows),'finding_entity_links':len(seen),'candidate_groups':len(candidates),'checks':['each source entity appears in exactly one group and mapping','every finding/entity link resolves','no cross-type or cross-scope automatic merges','document-scoped entities remain in one document','candidate entity IDs all exist'],'api_calls':0}
(result/'validation_report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
print(json.dumps(report,ensure_ascii=False))
print('TOP_ENTITIES')
for e in sorted(entities,key=lambda e:-e['source_count'])[:8]:print(e['canonical_name'],e['type'],e['source_count'])
print('ALIAS_EXAMPLES')
for e in [e for e in entities if 'EXPLICIT_ALIAS' in e['merge_methods']][:8]:print(e['canonical_name'],e['normalized_names'])
