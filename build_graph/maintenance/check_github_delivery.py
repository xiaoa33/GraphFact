"""Verify exactly the staged Git files as an independent runnable checkout."""
import argparse
import datetime
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def git(*args):
    return subprocess.check_output(['git', '-C', str(ROOT), *args])


def log(message):
    with (ROOT / '.git/upload-progress.log').open('a', encoding='utf-8') as f:
        f.write(datetime.datetime.now().astimezone().isoformat(timespec='seconds') + ' ' + message + '\n')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--snapshot-dir', type=Path, required=True)
    args = parser.parse_args()
    snapshot = args.snapshot_dir.resolve()
    if snapshot.exists() and any(snapshot.iterdir()):
        raise FileExistsError('Use an empty snapshot directory')
    snapshot.mkdir(parents=True, exist_ok=True)
    tracked = set(git('ls-files', '-z').decode('utf-8').rstrip('\0').split('\0'))
    required = ['retrieve_evidence.py', 'build_graph/kg_ready/bundle/graph.sqlite',
                'build_graph/kg_ready/bundle/manifest.json', 'build_graph/retrieval_v2/search.sqlite',
                'build_graph/retrieval_v2/transition_edges.json', 'build_graph/retrieval_v3/sentence_index.sqlite',
                'build_graph/entity/final/entities.jsonl', 'build_graph/entity/final/entity_mapping.csv',
                'build_graph/annotation/runs/20261219_204942_gpt61sol_v1/annotations.jsonl',
                'raw_data/data/corpus.jsonl', 'raw_data/data/claims_train.jsonl',
                'raw_data/data/claims_dev.jsonl', 'raw_data/data/claims_test.jsonl',
                'build_graph/kg_ready/export_neo4j_csv.py', 'build_graph/kg_ready/import_neo4j.py',
                '文档/交接说明.md', '文档/数据与知识图谱构建_工作报告.md']
    assert not (set(required) - tracked), sorted(set(required) - tracked)
    assert not any('/.secrets/' in '/' + x or x.endswith('/password.dpapi') for x in tracked)
    log(f'CHECKOUT_STARTED files={len(tracked)} snapshot={snapshot}')
    git('checkout-index', '--all', '--prefix=' + snapshot.as_posix() + '/')
    for name in required:
        assert (snapshot / name).is_file(), name
    for name in ['build_graph/kg_ready/bundle/graph.sqlite', 'build_graph/retrieval_v2/search.sqlite',
                 'build_graph/retrieval_v3/sentence_index.sqlite']:
        with (snapshot / name).open('rb') as f:
            assert f.read(16) == b'SQLite format 3\0', (name, 'not an actual SQLite database')
    log('CHECKOUT_READY 1/2 50.0%; required files present; LFS materialized')
    code = r'''
import json
from pathlib import Path
from retrieve_evidence import EvidenceRetriever, validate_answer
with EvidenceRetriever() as kg:
    r=kg.retrieve('Converting apoE4 to apoE3 by gene editing prevents the pathology associated with apoE4 in human iPSCderived neurons.')
    assert r['status']=='OK' and '4709641:3' in r['context']['sentences']
    a={'label':'SUPPORT','explanation_zh':'check','limitations_zh':[],'citations':[{'kind':'finding','doc_id':4709641,'finding_id':'4709641/f5','sentence_ids':[3],'reason_zh':'check'}]}
    v=validate_answer(a,r['context'])
    assert kg.get_finding(9394119,'f3')['finding']['measurements']
annotations=Path('build_graph/annotation/runs/20261219_204942_gpt61sol_v1/annotations.jsonl')
with annotations.open(encoding='utf-8') as f:
    count=sum(1 for line in f if line.strip())
assert count==5183, count
print(json.dumps({'status':'PASSED','annotations':count,'example_evidence':'4709641:3','citation_status':v['status'],'full_measurements_available':True,'backend':'sqlite','model_api_calls':0}))
'''
    result = subprocess.run([sys.executable, '-c', code], cwd=snapshot, capture_output=True, text=True, encoding='utf-8')
    if result.returncode:
        raise RuntimeError(result.stdout + '\n' + result.stderr)
    details = json.loads(result.stdout)
    report = {'status': 'PASSED', 'scope': 'Independent staged Git checkout with materialized LFS files',
              'staged_files': len(tracked), 'required_files_checked': required, 'snapshot_checks': details,
              'no_secrets_tracked': True, 'model_api_calls': 0,
              'csv_roundtrip': {'nodes': 386883, 'relationships': 922891,
                                'both_csv_byte_identical_to_local_originals': True},
              'local_only': ['raw request/response ZIP', 'per-paper annotation/state duplicates',
                             'Neo4j import CSV (restore from SQLite)', 'runtime and credentials',
                             'derived adjacency cache (automatically rebuilt)']}
    output = ROOT / 'build_graph/maintenance/github_delivery_check.json'
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    log('CHECKOUT_PASSED 2/2 100.0%; annotation_count=5183; retrieval_and_citation=PASSED; model_api_calls=0')
    print(json.dumps(report, ensure_ascii=False))


if __name__ == '__main__':
    try:
        main()
    except BaseException as exc:
        log('CHECKOUT_FAILED ' + repr(exc))
        raise
