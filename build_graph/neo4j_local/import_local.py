"""Resumable idempotent import into this project's local database."""
import os,subprocess,sys,time
from pathlib import Path
ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT/'_vendor'))
from setup_local_neo4j import credentials,config,log,start
from neo4j import GraphDatabase
def main():
    log('IMPORT_PREPARING',phase='waiting for server',api_calls=0)
    cfg=config();start()
    driver=GraphDatabase.driver(cfg['bolt_uri'],auth=('neo4j',credentials()))
    for i in range(120):
        try:driver.verify_connectivity();break
        except Exception:
            if i%10==0:log('SERVER_INITIALIZING',elapsed_seconds=i*2)
            time.sleep(2)
    else:raise RuntimeError('Neo4j did not become ready')
    driver.close()
    e=os.environ.copy();e['NEO4J_PASSWORD']=credentials();e['PYTHONPATH']=str(ROOT/'_vendor')
    script=ROOT.parent/'kg_ready'/'import_neo4j.py'
    p=subprocess.Popen([sys.executable,str(script),'--execute','--uri',cfg['bolt_uri'],'--user','neo4j','--database','neo4j','--batch-size','750'],env=e,stdout=(ROOT/'import_stdout.log').open('a'),stderr=(ROOT/'import_stderr.log').open('a'),creationflags=subprocess.CREATE_NO_WINDOW)
    log('IMPORT_STARTED',pid=p.pid,progress_log=str(script.parent/'neo4j_import_progress.log'))
    last=0
    while p.poll() is None:
        if time.monotonic()-last>=45:log('IMPORT_RUNNING',pid=p.pid,phase='CSV validation / nodes / relationships; see neo4j_import_progress.log');last=time.monotonic()
        time.sleep(2)
    log('IMPORT_EXITED',exit_code=p.returncode)
    if p.returncode:raise RuntimeError('Importer failed; inspect import_stderr.log')
if __name__=='__main__':
    try:main()
    except Exception as e:log('FAILED',error=str(e),exit_code=1);raise
