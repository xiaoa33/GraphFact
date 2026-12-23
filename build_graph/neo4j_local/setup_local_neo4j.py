"""Project-local Neo4j and Java; no system installation or model API calls."""
import datetime,hashlib,json,os,secrets,subprocess,sys,time,urllib.request,zipfile,ctypes
from pathlib import Path
ROOT=Path(__file__).resolve().parent
LOG=ROOT/'progress.log'
def log(event,**fields):
    with LOG.open('a',encoding='utf-8') as f:f.write(json.dumps(dict(time=datetime.datetime.now().astimezone().isoformat(timespec='seconds'),event=event,**fields),ensure_ascii=False)+'\n')
def download(url,path):
    if path.exists():return
    partial=path.with_suffix(path.suffix+'.partial');done=partial.stat().st_size if partial.exists() else 0
    req=urllib.request.Request(url,headers={'Range':f'bytes={done}-'} if done else {})
    with urllib.request.urlopen(req,timeout=90) as r:
        if r.status!=206:done=0
        total=done+int(r.headers.get('Content-Length',0));last=0
        with partial.open('ab' if done else 'wb') as f:
            while block:=r.read(1024*1024):
                f.write(block);done+=len(block)
                if time.monotonic()-last>10:
                    log('DOWNLOADING',file=path.name,completed=done,total=total,percent=round(done/total*100,2) if total else None);last=time.monotonic()
    partial.replace(path);log('DOWNLOADED',file=path.name,bytes=done)
def protect(raw,decode=False):
    class Blob(ctypes.Structure):_fields_=[('size',ctypes.c_ulong),('data',ctypes.POINTER(ctypes.c_ubyte))]
    buf=ctypes.create_string_buffer(raw);inp=Blob(len(raw),ctypes.cast(buf,ctypes.POINTER(ctypes.c_ubyte)));out=Blob()
    fn=ctypes.windll.crypt32.CryptUnprotectData if decode else ctypes.windll.crypt32.CryptProtectData
    if not fn(ctypes.byref(inp),None,None,None,None,0,ctypes.byref(out)):raise ctypes.WinError()
    result=ctypes.string_at(out.data,out.size);ctypes.windll.kernel32.LocalFree(out.data);return result
def credentials():return protect((ROOT/'password.dpapi').read_bytes(),True).decode()
def config():return json.loads((ROOT/'runtime.json').read_text(encoding='utf-8'))
def env():
    cfg=config();e=os.environ.copy();e['JAVA_HOME']=cfg['java_home'];e['NEO4J_HOME']=cfg['neo4j_home'];e['PATH']=cfg['java_home']+'\\bin;'+e['PATH'];return e
def start():
    import socket
    with socket.socket() as s:
        if s.connect_ex(('127.0.0.1',7687))==0:log('ALREADY_LISTENING',port=7687);return
    record=ROOT/'server_process.json'
    if record.exists():
        previous=json.loads(record.read_text(encoding='utf-8'))
        if (datetime.datetime.now()-datetime.datetime.fromisoformat(previous['started'])).total_seconds()<180:
            log('SERVER_STILL_STARTING',pid=previous['launcher_pid']);return
    cfg=config()
    p=subprocess.Popen(['cmd.exe','/d','/c',str(Path(cfg['neo4j_home'])/'bin'/'neo4j.bat'),'console'],cwd=cfg['neo4j_home'],env=env(),stdout=(ROOT/'server_stdout.log').open('a',encoding='utf-8'),stderr=(ROOT/'server_stderr.log').open('a',encoding='utf-8'),creationflags=subprocess.CREATE_NO_WINDOW)
    (ROOT/'server_process.json').write_text(json.dumps({'launcher_pid':p.pid,'started':datetime.datetime.now().isoformat()}),encoding='utf-8');log('SERVER_STARTING',pid=p.pid)
def setup():
    log('STARTED',phase='installing local Java21 and Neo4j5.26',api_calls=0)
    downloads=ROOT/'downloads';downloads.mkdir(exist_ok=True)
    meta=json.load(urllib.request.urlopen('https://api.azul.com/metadata/v1/zulu/packages/?java_version=21&os=windows&arch=x86_64&archive_type=zip&java_package_type=jdk&release_status=ga&availability_types=CA&latest=true&distro=zulu',timeout=45))
    item=next(x for x in meta if '-fx-' not in x['name'] and '-crac-' not in x['name'])
    packages=[('java',item['download_url']),('neo4j','https://dist.neo4j.org/neo4j-community-5.26.35-windows.zip')];paths={};records=[]
    for name,url in packages:
        path=downloads/url.rsplit('/',1)[1]
        for attempt in range(4):
            try:download(url,path);break
            except Exception as e:
                log('DOWNLOAD_RETRY',package=name,attempt=attempt+1,error=str(e))
                if attempt==3:raise
        dest=ROOT/name
        if not dest.exists():
            log('EXTRACTING',package=name)
            with zipfile.ZipFile(path) as z:z.extractall(dest)
        paths[name]=str(next(p for p in dest.iterdir() if p.is_dir()))
        records.append({'name':name,'url':url,'sha256':hashlib.sha256(path.read_bytes()).hexdigest(),'bytes':path.stat().st_size})
    alias=Path(r'C:\Users\xiamu\Documents\Codex\scifact-neo4j-local')
    if not alias.exists():
        subprocess.run(['powershell','-NoProfile','-Command','New-Item -ItemType Junction -Path $args[0] -Target $args[1]',str(alias),str(ROOT)],check=True,creationflags=subprocess.CREATE_NO_WINDOW)
    paths={k:str(alias/k/Path(v).name) for k,v in paths.items()}
    cfg={'java_home':paths['java'],'neo4j_home':paths['neo4j'],'ascii_junction':str(alias),'bolt_uri':'bolt://127.0.0.1:7687','http_url':'http://127.0.0.1:7474','database':'neo4j','user':'neo4j','packages':records}
    (ROOT/'runtime.json').write_text(json.dumps(cfg,ensure_ascii=False,indent=2),encoding='utf-8')
    conf=Path(paths['neo4j'])/'conf'/'neo4j.conf'
    marker='# Project SciFact local configuration'
    if marker not in conf.read_text(encoding='utf-8'):
        with conf.open('a',encoding='utf-8') as f:f.write('\n'+marker+'\nserver.default_listen_address=127.0.0.1\nserver.default_advertised_address=localhost\nserver.memory.heap.initial_size=256m\nserver.memory.heap.max_size=640m\nserver.memory.pagecache.size=192m\nserver.bolt.enabled=true\nserver.http.enabled=true\nserver.https.enabled=false\ndbms.usage_report.enabled=false\n')
    lines=conf.read_text(encoding='utf-8').splitlines();last={line.split('=',1)[0].strip():i for i,line in enumerate(lines) if line.strip() and not line.lstrip().startswith('#') and '=' in line}
    conf.write_text('\n'.join(line for i,line in enumerate(lines) if line.lstrip().startswith('#') or '=' not in line or last[line.split('=',1)[0].strip()]==i)+'\n',encoding='utf-8')
    if not (ROOT/'password.dpapi').exists():
        pwd=secrets.token_urlsafe(24);(ROOT/'password.dpapi').write_bytes(protect(pwd.encode()))
        result=subprocess.run(['cmd.exe','/d','/c',str(Path(paths['neo4j'])/'bin'/'neo4j-admin.bat'),'dbms','set-initial-password',pwd,'--require-password-change=false'],cwd=paths['neo4j'],env=env(),capture_output=True,text=True,timeout=120,creationflags=subprocess.CREATE_NO_WINDOW)
        log('PASSWORD_INITIALIZED',exit_code=result.returncode,output=result.stdout.replace(pwd,'[REDACTED]'),error=result.stderr.replace(pwd,'[REDACTED]'));result.check_returncode()
    subprocess.run([sys.executable,'-m','pip','install','--target',str(ROOT/'_vendor'),'neo4j>=5,<7'],check=True,stdout=(ROOT/'pip.log').open('w'),stderr=subprocess.STDOUT,creationflags=subprocess.CREATE_NO_WINDOW)
    start();log('SETUP_FINISHED',exit_code=0,api_calls=0)
if __name__=='__main__':
    try:setup() if len(sys.argv)==1 else start()
    except BaseException as e:log('FAILED',error=str(e),exit_code=1);raise
