import json,subprocess,sys,time,urllib.request,webbrowser
from pathlib import Path
ROOT=Path(__file__).resolve().parent;sys.path.insert(0,str(ROOT/'_vendor'))
from setup_local_neo4j import config,credentials,start,log
from neo4j import GraphDatabase
start();driver=GraphDatabase.driver(config()['bolt_uri'],auth=('neo4j',credentials()))
for attempt in range(120):
    try:driver.verify_connectivity();break
    except Exception:
        if attempt%20==0:log('WAITING_FOR_DATABASE',elapsed_seconds=attempt*2)
        time.sleep(2)
else:raise RuntimeError('Database startup timeout; see server_stderr.log')
driver.close()
try:urllib.request.urlopen('http://127.0.0.1:18765/api/status',timeout=10).close()
except Exception:
    p=subprocess.Popen([sys.executable,str(ROOT/'graph_service.py')],cwd=ROOT,stdout=(ROOT/'viewer_stdout.log').open('a'),stderr=(ROOT/'viewer_stderr.log').open('a'),creationflags=subprocess.CREATE_NO_WINDOW)
    (ROOT/'viewer_process.json').write_text(json.dumps({'pid':p.pid}),encoding='utf-8')
    for attempt in range(30):
        try:urllib.request.urlopen('http://127.0.0.1:18765/api/status',timeout=2).close();break
        except Exception:time.sleep(1)
    else:raise RuntimeError('Viewer startup timeout')
webbrowser.open('http://127.0.0.1:18765');log('GRAPH_OPENED',url='http://127.0.0.1:18765')
