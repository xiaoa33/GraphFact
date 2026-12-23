"""Verify the public handoff after cleanup and record reproducible asset hashes."""
import datetime
import hashlib
import json
import pathlib
import py_compile
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
BASE = ROOT / 'build_graph'
sys.path.insert(0, str(ROOT))


def save(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def log(message):
    with (BASE / 'maintenance/progress.log').open('a', encoding='utf-8') as f:
        f.write(datetime.datetime.now().astimezone().isoformat(timespec='seconds') + ' HANDOFF ' + message + '\n')


def sha256(path):
    h = hashlib.sha256()
    with path.open('rb') as f:
        for block in iter(lambda: f.read(4 * 1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()


def main():
    log('STARTED final verification; model_api_calls=0')
    from retrieve_evidence import EvidenceRetriever, validate_answer

    checks = {}
    with EvidenceRetriever() as kg:
        claim = 'Converting apoE4 to apoE3 by gene editing prevents the pathology associated with apoE4 in human iPSCderived neurons.'
        result = kg.retrieve(claim)
        assert result['status'] == 'OK'
        ctx = result['context']
        assert '4709641:3' in ctx['sentences']
        answer = {'label': 'SUPPORT', 'explanation_zh': '检查引用路径。', 'limitations_zh': [],
                  'citations': [{'kind': 'finding', 'finding_id': '4709641/f5', 'doc_id': 4709641,
                                 'sentence_ids': [3], 'reason_zh': '检查路径'}]}
        checks['valid_finding_citation'] = validate_answer(answer, ctx)
        answer['citations'][0] = {'kind': 'sentence', 'doc_id': 4709641, 'sentence_ids': [3], 'reason_zh': '检查路径'}
        checks['valid_sentence_citation'] = validate_answer(answer, ctx)
        answer['citations'][0]['sentence_ids'] = [999999]
        try:
            validate_answer(answer, ctx)
        except ValueError:
            checks['invalid_citation_rejected'] = True
        else:
            raise AssertionError('Invalid citation was not rejected')
        full = kg.get_finding(9394119, 'f3')
        assert full['finding']['measurements']
        checks['full_measurements_available'] = True
        checks['no_candidates_status'] = kg.retrieve('zzzzzzzzzzzzqwertyp42')['status']
        assert checks['no_candidates_status'] == 'NO_CANDIDATES'
    log('1/3 33.3% post-cleanup retrieval and citation checks passed')
    files = [ROOT / 'retrieve_evidence.py', *sorted((BASE / 'retrieval').glob('*.py')),
             BASE / 'maintenance/cleanup_handoff.py', BASE / 'neo4j_local/graph_service.py', BASE / 'kg_ready/export_neo4j_csv.py']
    for p in files:
        py_compile.compile(str(p), doraise=True)
    overlay = subprocess.run([sys.executable, '-m', 'build_graph.retrieval.apply_overlay'], cwd=ROOT,
                             capture_output=True, text=True, check=True)
    checks['overlay_dry_run'] = json.loads(overlay.stdout)
    checks['compiled_python_files'] = len(files)
    checks.update(status='PASSED', model_api_calls=0)
    save(BASE / 'retrieval/post_cleanup_checks.json', checks)
    log('2/3 66.7% module compilation and overlay dry-run passed; graph writes=0')
    critical = [*files, ROOT / 'README.md', ROOT / '文档/数据与知识图谱构建_工作报告.md', ROOT / '文档/交接说明.md',
                BASE / 'kg_ready/bundle/graph.sqlite', BASE / 'kg_ready/bundle/manifest.json',
                BASE / 'retrieval_v2/search.sqlite', BASE / 'retrieval_v2/transition_edges.json',
                BASE / 'retrieval_v3/sentence_index.sqlite', BASE / 'retrieval/graph_access.sqlite',
                BASE / 'retrieval/answer.schema.json', BASE / 'entity/final/entities.jsonl',
                BASE / 'entity/final/entity_mapping.csv',
                BASE / 'annotation/runs/20261219_204942_gpt61sol_v1/annotations.jsonl']
    assets = [{'path': p.relative_to(ROOT).as_posix(), 'bytes': p.stat().st_size, 'sha256': sha256(p)}
              for p in dict.fromkeys(critical)]
    clean = json.loads((BASE / 'maintenance/cleanup_manifest.json').read_text(encoding='utf-8'))
    release = json.loads((BASE / 'retrieval/release_checks.json').read_text(encoding='utf-8'))
    parity = json.loads((BASE / 'retrieval/backend_parity.json').read_text(encoding='utf-8'))
    assert release['status'] == parity['status'] == 'PASSED'
    manifest = {'status': 'READY_FOR_HANDOFF', 'created': datetime.datetime.now().astimezone().isoformat(),
                'entrypoint': 'retrieve_evidence.py', 'method_version': 'v3-final',
                'default_backend': 'sqlite', 'optional_backend': 'neo4j', 'model_api_calls_this_task': 0,
                'graph': {'nodes': 386883, 'base_relationships': 922891, 'audited_overlay_relationships': 2,
                          'logical_relationships': 922893, 'namespace': 'scifact_v1_2dad77882e'},
                'checks': {'frozen_v3_regression_cases': release['cases'], 'regression_status': release['status'],
                           'sqlite_neo4j_parity_cases': len(parity['records']), 'backend_parity_status': parity['status'],
                           'post_cleanup_status': checks['status']},
                'cleanup': {'manifest': 'build_graph/maintenance/cleanup_manifest.json',
                            'trace_files_verified': clean['trace_files_verified'],
                            'net_cleanup_saved_bytes': clean['net_cleanup_saved_bytes'],
                            'net_cleanup_saved_GiB': clean['net_cleanup_saved_GiB']},
                'assets': assets,
                'notes': ['Hashes describe this frozen handoff; recompute after intentional changes.',
                          'Source CSV/SQLite contain base edges; API overlays two audited conversion edges.',
                          'Original export manifest is preserved; this file records current handoff readiness.',
                          'Credentials, native Neo4j database and runtime are excluded from the asset list.',
                          'SQLite graph and FTS indices must be rebuilt together after corpus updates.']}
    save(BASE / 'handoff_manifest.json', manifest)
    log('3/3 100.0% FINISHED status=READY_FOR_HANDOFF exit_code=0; handoff_manifest.json written')
    print(json.dumps({'status': manifest['status'], 'assets': len(assets), 'model_api_calls': 0}))


if __name__ == '__main__':
    try:
        main()
    except BaseException as exc:
        log('FAILED exit_code=1 ' + repr(exc))
        raise
