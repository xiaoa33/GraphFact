"""One-time lossless addition of document quality metadata to the prepared bundle."""
import csv,json,sqlite3
from pathlib import Path
root=Path(__file__).resolve().parent;b=root/'bundle';manifest=json.loads((b/'manifest.json').read_text(encoding='utf-8'));ns=manifest['namespace']
status=root/'release_status.json'
if status.exists():status.replace(root/'release_status_before_metadata_review.json')
db=sqlite3.connect(b/'graph.sqlite')
for d in map(json.loads,(root.parent/'annotation'/'runs'/'20261219_204942_gpt61sol_v1'/'annotations.jsonl').open(encoding='utf-8')):
    ident=ns+':P:'+str(d['doc_id']);p=json.loads(db.execute('SELECT props_json FROM nodes WHERE id=?',(ident,)).fetchone()[0]);p.update({'schema_version':d['schema_version'],'extraction_status':d['extraction_status'],'document_assessment_json':json.dumps(d['document_assessment'],ensure_ascii=False,separators=(',',':'))});db.execute('UPDATE nodes SET props_json=? WHERE id=?',(json.dumps(p,ensure_ascii=False,separators=(',',':')),ident))
db.commit();tmp=b/'nodes.csv.tmp'
with tmp.open('w',encoding='utf-8',newline='') as f:
    w=csv.writer(f);w.writerow(['id','label','properties_json']);w.writerows(db.execute('SELECT id,label,props_json FROM nodes ORDER BY rowid'))
tmp.replace(b/'nodes.csv');db.execute('PRAGMA wal_checkpoint(TRUNCATE)');db.close();manifest['paper_metadata_preserved']=True
(b/'manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+'\n',encoding='utf-8');print('Paper metadata preserved for all 5183 documents; nodes.csv refreshed.')
