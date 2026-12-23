"""Import only the audited conversion overlay after the base Neo4j CSV import."""
import argparse,json,os
from pathlib import Path

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--execute',action='store_true');parser.add_argument('--uri',default=os.environ.get('NEO4J_URI','bolt://127.0.0.1:7687'));parser.add_argument('--user',default=os.environ.get('NEO4J_USER','neo4j'));parser.add_argument('--database',default=os.environ.get('NEO4J_DATABASE','neo4j'));args=parser.parse_args()
    base=Path(__file__).resolve().parents[1];edges=json.loads((base/'retrieval_v2/transition_edges.json').read_text(encoding='utf-8'))
    assert all(e['type'] in ('TRANSITION_FROM','TRANSITION_TO') and e['props']['identity_assertion'] is False for e in edges)
    if not args.execute:print(json.dumps({'mode':'dry-run','edges':len(edges),'writes':0,'model_api_calls':0}));return
    secret=os.environ.get('NEO4J_PASSWORD')
    if not secret:raise ValueError('Set NEO4J_PASSWORD; do not put passwords in source files')
    from neo4j import GraphDatabase
    with GraphDatabase.driver(args.uri,auth=(args.user,secret)) as driver:
        driver.verify_connectivity()
        with driver.session(database=args.database) as session:
            for kind in ('TRANSITION_FROM','TRANSITION_TO'):
                batch=[e for e in edges if e['type']==kind]
                def transaction(tx):
                    count=tx.run('UNWIND $rows AS row MATCH (a:Finding {id:row.source}) MATCH (b:SourceEntity {id:row.target}) MERGE (a)-[r:'+kind+' {id:row.id}]->(b) SET r += row.props RETURN count(r) AS n',rows=batch).single()['n']
                    if count!=len(batch):raise RuntimeError('Missing graph endpoints; overlay transaction rolled back')
                session.execute_write(transaction)
    print(json.dumps({'status':'APPLIED','edges':len(edges),'idempotent':True,'model_api_calls':0}))
if __name__=='__main__':main()
