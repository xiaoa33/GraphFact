"""Loopback read-only graph viewer. Every displayed graph is read from Neo4j."""
import json,sys,time,urllib.parse,sqlite3
from pathlib import Path
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT/'_vendor'))
from neo4j import GraphDatabase
from setup_local_neo4j import config,credentials,log
DRIVER=GraphDatabase.driver(config()['bolt_uri'],auth=('neo4j',credentials()),max_connection_pool_size=4)
def fulltext(text):
    import re
    terms=re.findall(r'[A-Za-z0-9]+',text)
    stop={'the','a','an','is','are','of','in','on','for','to','and','or','with','that','by','as','from','was','were','be','been','not','no','than','at','more','less','have','has','can','do','does','it','its'}
    return ' OR '.join('"'+t+'"' for t in terms if t.lower() not in stop) or '"'+(terms[0] if terms else 'ApoE4')+'"'
def graph(text):
    with DRIVER.session(database='neo4j') as s:
        enriched=None
        index_path=ROOT.parent/'retrieval_v2'/'search.sqlite'
        v3_ready=ROOT.parent/'retrieval_v3'/'checks.json'
        if v3_ready.exists():
            sys.path.insert(0,str(v3_ready.parent));from retrieval_v3 import retrieve_context
            enriched=retrieve_context(s,text);ctx=enriched['context'];topdocs={p['doc_id'] for p in ctx['papers'][:3]}
            shown=[fid for fid,f in ctx['findings'].items() if f['doc_id'] in topdocs][:6]
            ids=['scifact_v1_2dad77882e:F:'+fid.replace('/',':') for fid in shown]
        elif index_path.exists():
            sys.path.insert(0,str(index_path.parent))
            from retrieval_v2 import search
            with sqlite3.connect('file:'+index_path.as_posix()+'?mode=ro',uri=True) as index:
                found=search(index,text)
            ids=found['finding_node_ids'][:8]
        else:
            hits=list(s.run("CALL db.index.fulltext.queryNodes('finding_text',$q,{limit:8}) YIELD node,score RETURN node.id AS id,score ORDER BY score DESC",q=fulltext(text)))
            ids=[h['id'] for h in hits]
        nodes={};edges={}
        records=s.run('MATCH (f:Finding) WHERE f.id IN $ids OPTIONAL MATCH (f)-[r:EVIDENCED_BY|REFERENCES|TRANSITION_FROM|TRANSITION_TO]->(n) RETURN f,collect({r:r,n:n}) AS connected',ids=ids)
        for row in records:
            f=row['f'];nodes[f['id']]={'id':f['id'],'label':'Finding','properties':dict(f)}
            for pair in row['connected']:
                n=pair['n'];r=pair['r']
                if n is None:continue
                label='Sentence' if 'Sentence' in n.labels else 'SourceEntity'
                if enriched and label=='Sentence' and f"{n['doc_id']}:{n['sentence_id']}" not in ctx['sentences']:continue
                nodes[n['id']]={'id':n['id'],'label':label,'properties':dict(n)}
                edges[r['id']]={'id':r['id'],'source':f['id'],'target':n['id'],'type':r.type}
        for row in s.run('MATCH (f:Finding) WHERE f.id IN $ids MATCH (p:Paper)-[r:HAS_FINDING]->(f) RETURN p,r,f.id AS fid',ids=ids):
            n=row['p'];r=row['r'];nodes[n['id']]={'id':n['id'],'label':'Paper','properties':dict(n)};edges[r['id']]={'id':r['id'],'source':n['id'],'target':row['fid'],'type':r.type}
        for row in s.run('MATCH (f:Finding) WHERE f.id IN $ids MATCH (f)-[:REFERENCES|TRANSITION_FROM|TRANSITION_TO]->(r:SourceEntity)-[rel:RESOLVES_TO]->(e:Entity) RETURN DISTINCT r.id AS rid,e,rel',ids=ids):
            e=row['e'];rel=row['rel'];nodes[e['id']]={'id':e['id'],'label':'Entity','properties':dict(e)};edges[rel['id']]={'id':rel['id'],'source':row['rid'],'target':e['id'],'type':rel.type}
        if enriched:
            selected=sorted([row for row in ctx['sentences'].values() if row['doc_id'] in topdocs],key=lambda row:(-enriched['candidate_sentences'][f"{row['doc_id']}:{row['sentence_id']}"]['score'],row['doc_id'],row['sentence_id']))[:12]
            sentence_ids=[row['node_id'] for row in selected]
            for row in s.run('MATCH (p:Paper)-[r:HAS_SENTENCE]->(s:Sentence) WHERE s.id IN $ids RETURN p,r,s',ids=sentence_ids):
                p=row['p'];sent=row['s'];rel=row['r'];props=dict(sent);retr=ctx['sentences'][f"{sent['doc_id']}:{sent['sentence_id']}"];props['检索角色']='上下文邻句' if retr['retrieval_role']=='neighbor_context' else '检索候选句';props['可引用路径']='论文→原句；若有实际证据边，也可通过研究发现引用'
                nodes[p['id']]={'id':p['id'],'label':'Paper','properties':dict(p)};nodes[sent['id']]={'id':sent['id'],'label':'Sentence','properties':props};edges[rel['id']]={'id':rel['id'],'source':p['id'],'target':sent['id'],'type':rel.type}
    return {'query':text,'source':'live Neo4j Bolt query','nodes':list(nodes.values()),'edges':list(edges.values())}
class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        url=urllib.parse.urlsplit(self.path)
        try:
            if url.path=='/api/graph':data=json.dumps(graph(urllib.parse.parse_qs(url.query).get('q',['ApoE4'])[0][:500]),ensure_ascii=False).encode();mime='application/json; charset=utf-8'
            elif url.path=='/api/status':
                with DRIVER.session(database='neo4j') as s:
                    n=s.run('MATCH (n:KGNode) RETURN count(n) AS n').single()['n'];r=s.run('MATCH ()-[r]->() RETURN count(r) AS n').single()['n']
                data=json.dumps({'nodes':n,'relationships':r,'database':'Neo4j Community 5.26.35','api_calls':0}).encode();mime='application/json'
            elif url.path=='/api/validation':
                p=ROOT.parent/'validation_20'/'report.json';data=p.read_bytes() if p.exists() else b'{"status":"RUNNING"}';mime='application/json; charset=utf-8'
            elif url.path=='/api/comparison':
                p=ROOT.parent/'deepseek_20_v2'/'comparison.json';data=p.read_bytes() if p.exists() else b'{"status":"RUNNING"}';mime='application/json; charset=utf-8'
            elif url.path=='/api/evidence':
                sys.path.insert(0,str(ROOT.parent/'retrieval_v3'));from retrieval_v3 import retrieve_context
                query=urllib.parse.parse_qs(url.query).get('q',['ApoE4'])[0][:500]
                with DRIVER.session(database='neo4j') as session:result=retrieve_context(session,query)
                data=json.dumps({'version':'3.0','context':result['context'],'packing':result['packing'],'model_api_calls':0},ensure_ascii=False).encode();mime='application/json; charset=utf-8'
            elif url.path=='/api/coverage_v3':
                p=ROOT.parent/'retrieval_v3/report.json';data=p.read_bytes() if p.exists() else b'{"status":"RUNNING"}';mime='application/json; charset=utf-8'
            elif url.path in ('/','/index.html'):data=(ROOT/'index.html').read_bytes();mime='text/html; charset=utf-8'
            else:self.send_error(404);return
            self.send_response(200);self.send_header('Content-Type',mime);self.send_header('Cache-Control','no-store');self.send_header('X-Content-Type-Options','nosniff');self.end_headers();self.wfile.write(data)
        except Exception as e:self.send_error(500,str(e))
    def log_message(self,*args):pass
if __name__=='__main__':
    DRIVER.verify_connectivity();server=ThreadingHTTPServer(('127.0.0.1',18765),Handler);log('VIEWER_STARTED',url='http://127.0.0.1:18765');server.serve_forever()
