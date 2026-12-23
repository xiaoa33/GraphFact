"""Explicit, project-bounded cleanup with verified archives and a deletion ledger."""
import argparse,datetime,hashlib,json,os,shutil,zipfile
from pathlib import Path
BASE=Path(__file__).resolve().parents[1]
OUT=BASE/'maintenance';OUT.mkdir(exist_ok=True)
RUN=BASE/'annotation/runs/20261219_204942_gpt61sol_v1'
def log(event,**fields):
    with (OUT/'progress.log').open('a',encoding='utf-8') as f:f.write(datetime.datetime.now().astimezone().isoformat(timespec='seconds')+' '+event+' '+json.dumps(fields,ensure_ascii=False)+'\n')
def safe(p):
    q=p.resolve();root=BASE.resolve()
    if q==root or not q.is_relative_to(root):raise RuntimeError('Cleanup target outside project build_graph: '+str(q))
    if p.is_symlink() or (hasattr(p,'is_junction') and p.is_junction()):raise RuntimeError('Refusing a symlink/junction: '+str(p))
    return q
def digest(p):
    h=hashlib.sha256()
    with p.open('rb') as f:
        for data in iter(lambda:f.read(1024*1024),b''):h.update(data)
    return h.hexdigest()
def regular_files(root):
    safe(root);result=[]
    for path,dirs,files in os.walk(root,followlinks=False):
        for name in dirs:safe(Path(path)/name)
        for name in files:
            p=Path(path)/name;safe(p);result.append(p)
    return sorted(result)
def archive(files,destination,anchor):
    files=[p for p in files if p.exists()];safe(destination)
    if destination.exists():
        with zipfile.ZipFile(destination) as z:manifest=json.loads(z.read('_manifest.json'))
        return manifest
    temporary=destination.with_suffix('.zip.building');manifest={}
    with zipfile.ZipFile(temporary,'w',compression=zipfile.ZIP_DEFLATED,compresslevel=1,allowZip64=True) as z:
        for i,p in enumerate(files,1):
            name=p.relative_to(anchor).as_posix();manifest[name]={'sha256':digest(p),'bytes':p.stat().st_size};z.write(p,name)
            if i%500==0:log('ARCHIVING',archive=destination.name,completed=i,total=len(files),percent=round(i/len(files)*100,2))
        z.writestr('_manifest.json',json.dumps(manifest,ensure_ascii=False))
    with zipfile.ZipFile(temporary) as z:
        for i,(name,info) in enumerate(manifest.items(),1):
            if hashlib.sha256(z.read(name)).hexdigest()!=info['sha256']:raise RuntimeError('Archive verification failed: '+name)
            if i%500==0:log('VERIFYING_ARCHIVE',archive=destination.name,completed=i,total=len(manifest),percent=round(i/len(manifest)*100,2))
    temporary.replace(destination);log('ARCHIVE_VERIFIED',archive=str(destination.relative_to(BASE)),files=len(manifest),bytes=destination.stat().st_size);return manifest
def delete_files(files,anchor,manifest,ledger):
    for p in files:
        if not p.exists():continue
        safe(p);key=p.relative_to(anchor).as_posix()
        if digest(p)!=manifest[key]['sha256']:raise RuntimeError('Source changed after archiving: '+key)
        size=p.stat().st_size;p.unlink();ledger.append({'path':str(p.relative_to(BASE)),'bytes':size,'action':'archived_then_removed'})
def delete_tree(p,ledger,reason):
    if not p.exists():return
    files=regular_files(p);size=sum(f.stat().st_size for f in files);shutil.rmtree(safe(p));ledger.append({'path':str(p.relative_to(BASE)),'bytes':size,'files':len(files),'action':'discarded_reproducible_intermediate','reason':reason});log('REMOVED',path=str(p.relative_to(BASE)),bytes=size)
def execute():
    prior=OUT/'cleanup_manifest.json'
    if prior.exists() and json.loads(prior.read_text(encoding='utf-8')).get('status')=='COMPLETED':
        print('Cleanup already completed; original ledger preserved. Use --restore-traces to restore archived traces.');return
    log('STARTED',phase='verified project cleanup',model_api_calls=0);ledger=[];explore=BASE/'exploration';explore.mkdir(exist_ok=True)
    # Expensive original model traces are archived byte-for-byte, not discarded.
    trace_dirs=[RUN/'requests',RUN/'audit_requests'];trace_files=[p for d in trace_dirs if d.exists() for p in regular_files(d)]
    destination=RUN/'原始请求响应_归档.zip'
    if trace_files:
        manifest=archive(trace_files,destination,RUN);delete_files(trace_files,RUN,manifest,ledger)
        for d in trace_dirs:
            if d.exists():shutil.rmtree(safe(d))
    # Preserve code, rules and summary checks of rejected variants before dropping large duplicate data.
    for relative in ['entity/_review_archive','kg_ready/_review_archive']:
        directory=BASE/relative
        if directory.exists():
            for p in regular_files(directory):
                if p.suffix=='.py' or p.name in ('summary.json','rules.json','validation_report.json'):
                    target=explore/'failed_versions'/relative.replace('/','_')/p.relative_to(directory);target.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(p,target)
            delete_tree(directory,ledger,'Failed pre-publication duplicate; code/rules/summaries preserved in exploration/failed_versions')
    for name in ['development_iteration_01','development_iteration_02']:
        directory=BASE/'retrieval_v2'/name
        if directory.exists():
            summary={}
            report=directory/'retrieval_report.json'
            if report.exists():summary=json.loads(report.read_text(encoding='utf-8')).get('summary',{})
            (directory/'iteration_summary.json').write_text(json.dumps({'summary':summary,'note':'Large repeated per-question retrieval data removed; source and checks retained.'},ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
            for name2 in ['retrieval_report.json','blind_retrieval_20.json']:
                p=directory/name2
                if p.exists():size=p.stat().st_size;p.unlink();ledger.append({'path':str(p.relative_to(BASE)),'bytes':size,'action':'removed_duplicate_development_payload','replacement':str((directory/'iteration_summary.json').relative_to(BASE))})
    helpers=['kg_ready/finish_kg.py','kg_ready/write_kg_docs.py','retrieval_v2/finish_v2.py','retrieval_v2/install_viewer_v2.py','retrieval_v2/graph_service.py','retrieval_v3/finish_retrieval_v3.py','retrieval_v3/install_viewer_v3.py','retrieval_v3/graph_service.py','deepseek_20/finish_deepseek_delivery.py','neo4j_local/complete_delivery.py','neo4j_local/fix_runtime_path.py']
    helperfiles=[BASE/p for p in helpers if (BASE/p).exists()]
    if helperfiles:
        manifest=archive(helperfiles,explore/'一次性维护脚本_归档.zip',BASE);delete_files(helperfiles,BASE,manifest,ledger)
    # Installed Java/Neo4j and all database files remain; downloaded ZIPs are reproducible copies.
    delete_tree(BASE/'neo4j_local/downloads',ledger,'Installer ZIP copies; installed runtimes plus official download URLs/SHA256 remain in runtime.json')
    # Removing caches affects no frozen evidence or source code.
    for parent in list(BASE.iterdir()):
        if parent.is_dir() and parent.name not in ('neo4j_local','annotation'):
            delete_tree(parent/'__pycache__',ledger,'Regenerable Python bytecode')
    total=sum(x['bytes'] for x in ledger);result={'completed':datetime.datetime.now().astimezone().isoformat(),'status':'COMPLETED','model_api_calls':0,'removed_original_file_bytes':total,'removed_original_MB':round(total/1024**2,2),'request_trace_archive':str(destination.relative_to(BASE)),'trace_archive_bytes':destination.stat().st_size if destination.exists() else 0,'preserved':['raw_data','final annotations.jsonl and per-paper annotations/state','entity/final plus required earlier-stage inputs','kg_ready/bundle','all final experiment reports and actual model outputs','installed Neo4j/Java and database','API secrets and database password files untouched'],'ledger':ledger}
    (OUT/'cleanup_manifest.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf-8');log('FINISHED',phase='cleanup',exit_code=0,removed_original_MB=result['removed_original_MB']);print(json.dumps({k:v for k,v in result.items() if k!='ledger'},ensure_ascii=False))
def restore_traces():
    path=RUN/'原始请求响应_归档.zip'
    with zipfile.ZipFile(path) as z:
        manifest=json.loads(z.read('_manifest.json'))
        for name,info in manifest.items():
            if Path(name).parts[0] not in ('requests','audit_requests'):raise RuntimeError('Unexpected archive path')
            target=RUN/name;safe(target)
            if target.exists():
                if digest(target)!=info['sha256']:raise RuntimeError('Refusing to overwrite different restored trace: '+name)
                continue
            data=z.read(name)
            if hashlib.sha256(data).hexdigest()!=info['sha256']:raise RuntimeError('Corrupted trace archive')
            target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(data)
    print('Original request/response traces restored; no API calls.')
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--execute',action='store_true');p.add_argument('--restore-traces',action='store_true');a=p.parse_args()
    if a.restore_traces:restore_traces()
    elif a.execute:execute()
    else:print('Dry run. Explicit targets: annotation request/audit trace directories (verified ZIP), rejected review archives, duplicate local-development payloads, archived one-off helpers, downloaded installer ZIPs, selected Python bytecode. Use --execute to apply.')
