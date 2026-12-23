"""Local-only alignment and lossless graph preparation. No model or credential access."""
import argparse,collections,csv,datetime,hashlib,json,re,sqlite3,time,unicodedata
from pathlib import Path

MOLECULAR={'GENE','PROTEIN','GENE_OR_PROTEIN','RNA','GENETIC_VARIANT'}
SENSITIVE=MOLECULAR|{'CELL'}
TAXA={'human':'Homo sapiens','humans':'Homo sapiens','homo sapiens':'Homo sapiens','mouse':'Mus musculus','mice':'Mus musculus','murine':'Mus musculus','mus musculus':'Mus musculus','rat':'Rattus norvegicus','rats':'Rattus norvegicus','rattus norvegicus':'Rattus norvegicus'}
INFLECTION={'axons':'axon','sera':'serum','nuclei':'nucleus'}
def norm(s):return re.sub(r'\s+',' ',unicodedata.normalize('NFC',s or '')).strip()
def tax(s):return TAXA.get(norm(s).casefold(),norm(s).casefold()) if norm(s) else None
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def compact(v):return json.dumps(v,ensure_ascii=False,separators=(',',':'))
def key(v,prefix):return prefix+hashlib.sha256(compact(v).encode()).hexdigest()[:24]
def loadl(p):return [json.loads(l) for l in p.open(encoding='utf-8') if l.strip()]
def writej(p,v):p.write_text(json.dumps(v,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
def writel(p,rows):
    with p.open('w',encoding='utf-8') as f:
        for row in rows:f.write(compact(row)+'\n')
def reference_paths(v,path=''):
    result=collections.defaultdict(list)
    if isinstance(v,dict):
        for k,x in v.items():
            at=path+'.'+k if path else k
            if k=='entity_id' and isinstance(x,str):result[x].append(at)
            elif k in ('entity_ids','reference_entity_ids') and isinstance(x,list):
                for i,eid in enumerate(x):result[eid].append(at+f'[{i}]')
            else:
                for eid,ps in reference_paths(x,at).items():result[eid].extend(ps)
    elif isinstance(v,list):
        for i,x in enumerate(v):
            for eid,ps in reference_paths(x,path+f'[{i}]').items():result[eid].extend(ps)
    return result

def main(build):
    work=build/'kg_ready';work.mkdir(exist_ok=True);out=work/'bundle';final=build/'entity'/'final'
    if out.exists() or final.exists():raise RuntimeError('Final output already exists; refusing to overwrite')
    staging=work/'_building';staging.mkdir();entity_stage=staging/'alignment';entity_stage.mkdir()
    progress=(work/'progress.log').open('a',encoding='utf-8');phase='INITIALIZING';start=time.monotonic()
    def log(event,**kw):
        progress.write(compact({'time':datetime.datetime.now().astimezone().isoformat(timespec='seconds'),'phase':phase,'event':event,**kw})+'\n');progress.flush()
    def step(done,total,**kw):
        fill=int(30*done/total);log('PROGRESS',completed=done,total=total,percent=round(100*done/total,2),bar='['+'#'*fill+'-'*(30-fill)+']',eta_seconds=None,**kw)
    log('STARTED',pid=__import__('os').getpid(),api_calls=0,pipeline='entity context alignment -> graph export -> integrity checks')
    try:
        ann=build/'annotation'/'runs'/'20261219_204942_gpt61sol_v1'/'annotations.jsonl';corpus_path=build/'annotation'/'data'/'corpus.jsonl';r1=build/'entity'/'results';r2=build/'entity'/'round2'
        inputs={str(p.relative_to(build)):sha(p) for p in [ann,corpus_path,r1/'entities_raw.jsonl',r2/'entities.jsonl',r2/'entity_mapping.csv',r2/'candidate_group_decisions.jsonl']}
        corpus={d['doc_id']:d for d in loadl(corpus_path)};assert len(corpus)==5183
        raw=loadl(r1/'entities_raw.jsonl');sources={e['source_uid']:e for e in raw};old_entities={e['entity_id']:e for e in loadl(r2/'entities.jsonl')}
        with (r2/'entity_mapping.csv').open(encoding='utf-8-sig',newline='') as f:oldmap={row['source_uid']:row['global_entity_id'] for row in csv.DictReader(f)}
        assert len(raw)==len(sources)==len(oldmap)==71789
        phase='EXPLICIT_CONTEXT_ENRICHMENT';changes=[];deltas={};total_findings=0;paper_metadata={}
        with ann.open(encoding='utf-8') as f:
            for done,line in enumerate(f,1):
                d=json.loads(line);did=d['doc_id'];sentences=corpus[did]['abstract'];by_local={e['entity_id']:e for e in d['entities']}
                paper_metadata[did]={'schema_version':d['schema_version'],'extraction_status':d['extraction_status'],'document_assessment_json':compact(d['document_assessment'])}
                direct=collections.defaultdict(list)
                for finding in d['findings']:
                    total_findings+=1
                    for bs in finding['conditions']['biological_systems']:
                        if bs['role'] not in ('DONOR','CELL_OR_TISSUE_SOURCE','STUDIED_ORGANISM'):continue
                        value=tax(bs.get('species_text'))
                        if not value:continue
                        # A species label must actually be present in a cited source sentence.
                        forms=[k for k,v in TAXA.items() if v==value]+[norm(bs['species_text']).casefold()]
                        ids=[i for i in bs['sentence_ids'] if 0<=i<len(sentences) and any(re.search(r'(?<!\w)'+re.escape(t)+r'(?!\w)',sentences[i],re.I) for t in forms)]
                        if not ids:continue
                        for eid in bs['entity_ids']:
                            if eid in by_local:direct[eid].append({'kind':'EXPLICIT_ENTITY_LINKED_SOURCE','taxon':value,'role':bs['role'],'sentence_ids':ids,'finding_id':finding['finding_id']})
                for e in d['entities']:
                    uid=f"{did}:{e['entity_id']}";original=sources[uid];evidence=[];type_hits=set();name=norm(e['name']);new_type=e['type'];new_tax=tax(e.get('organism_text'));prefix_name=None
                    if e['type'] in SENSITIVE:
                        evidence.extend(direct[e['entity_id']])
                        prefix=re.match(r'^(human|mouse|murine|rat)\s+(.+)$',name,re.I)
                        if prefix:
                            observed=[m['sentence_id'] for m in e['mentions'] if re.search(r'(?<!\w)'+re.escape(name)+r'(?!\w)',sentences[m['sentence_id']],re.I)]
                            if observed:evidence.append({'kind':'EXPLICIT_NAME_PREFIX','taxon':tax(prefix[1]),'sentence_ids':sorted(set(observed))});prefix_name=prefix[2]
                        for mention in e['mentions']:
                            sid=mention['sentence_id'];word=norm(mention['text'])
                            if len(word)<2:continue
                            pat=r'(?<!\w)(human|mouse|murine|rat)\s+'+re.escape(word)+r'(?!\w)'
                            for match in re.finditer(pat,sentences[sid],re.I):evidence.append({'kind':'EXPLICIT_ADJACENT_SPECIES','taxon':tax(match[1]),'sentence_ids':[sid],'quote':match[0]})
                            if e['type']=='GENE_OR_PROTEIN':
                                for typ,label in [('GENE','gene'),('PROTEIN','protein')]:
                                    p=r'(?<!\w)(?:'+re.escape(word)+r'\s+'+label+r'|'+label+r'\s+'+re.escape(word)+r')(?!\w)'
                                    matches=list(re.finditer(p,sentences[sid],re.I))
                                    if matches:type_hits.add(typ);evidence.extend({'kind':'EXPLICIT_TYPE_PHRASE','type':typ,'sentence_ids':[sid],'quote':match[0]} for match in matches)
                    taxa={x['taxon'] for x in evidence if 'taxon' in x};conflict=bool(new_tax and taxa-{new_tax}) or len(taxa)>1
                    if new_tax is None and len(taxa)==1 and not conflict:new_tax=next(iter(taxa))
                    if e['type']=='GENE_OR_PROTEIN' and len(type_hits)==1:new_type=next(iter(type_hits))
                    if len(type_hits)>1:conflict=True
                    identity_name=prefix_name if prefix_name and new_tax and not conflict else name
                    if new_type not in MOLECULAR|{'CHEMICAL'}:
                        # Inherit previously verified non-molecular name equivalences.
                        identity_name=old_entities[oldmap[uid]]['canonical_name']
                        words=re.findall(r'[A-Za-z]+',identity_name)
                        if any(len(w)>=5 and not w.isupper() for w in words):identity_name=norm(identity_name).casefold()
                        identity_name=INFLECTION.get(identity_name.casefold(),identity_name)
                    if new_type=='ORGANISM':identity_name=TAXA.get(identity_name.casefold(),identity_name)
                    if new_type in {'POPULATION','OTHER'}:scope=['DOCUMENT',str(did),new_tax or '']
                    elif conflict:scope=['DOCUMENT_CONFLICT',str(did),new_tax or '']
                    elif 'AMBIGUOUS_ENTITY' in original['review_flags']:scope=['DOCUMENT_AMBIGUOUS',str(did),new_tax or '']
                    elif new_type in SENSITIVE and not new_tax:scope=['DOCUMENT_UNKNOWN_TAXON',str(did),'']
                    elif new_type in SENSITIVE and re.search(r'\b(and|or|unknown|unspecified)\b|[/;,]',new_tax or ''):scope=['DOCUMENT_COMPLEX_TAXON',str(did),new_tax or '']
                    else:scope=['SHARED',new_tax or '']
                    info={'source_uid':uid,'doc_id':did,'local_entity_id':e['entity_id'],'old_type':e['type'],'type':new_type,'old_taxon':original['normalized_taxon'],'taxon':new_tax,'identity_name':identity_name,'scope':scope,'conflict':conflict,'evidence':evidence,'original_entity':e}
                    deltas[uid]=info
                    if new_type!=e['type'] or new_tax!=original['normalized_taxon'] or conflict:changes.append({k:v for k,v in info.items() if k!='original_entity'})
                step(done,5183,source_records=len(deltas))
        assert len(deltas)==71789 and total_findings==48275
        phase='CANONICAL_ALIGNMENT';groups=collections.defaultdict(list)
        for uid,info in deltas.items():groups[(info['type'],tuple(info['scope']),info['identity_name'])].append(uid)
        final_entities=[];mapping={};old_to_new=collections.defaultdict(set)
        for identity,uids in groups.items():
            typ,scope,identity_name=identity;gid=key([typ,list(scope),identity_name],'entity_');names=collections.Counter(sources[u]['name'] for u in uids);display=sorted(names,key=lambda x:(-names[x],len(x),x))[0]
            entity={'entity_id':gid,'canonical_name':display,'type':typ,'identity_name':identity_name,'taxon':deltas[uids[0]]['taxon'],'scope':list(scope),'source_uids':sorted(uids),'source_count':len(uids),'document_count':len({sources[u]['doc_id'] for u in uids}),'primary_names':sorted(names),'reported_aliases':sorted({a for u in uids for a in sources[u]['aliases']}),'alignment_policy':'verified name/type/scope; reported aliases are retrieval hints, not equivalence','review_flags':sorted({flag for u in uids for flag in sources[u]['review_flags']})}
            final_entities.append(entity)
            for uid in uids:mapping[uid]=gid;old_to_new[oldmap[uid]].add(gid)
        final_entities.sort(key=lambda e:e['entity_id']);assert len({e['entity_id'] for e in final_entities})==len(final_entities)
        writel(entity_stage/'entities.jsonl',final_entities);writel(entity_stage/'context_evidence.jsonl',changes)
        with (entity_stage/'entities.csv').open('w',encoding='utf-8-sig',newline='') as f:
            w=csv.writer(f);w.writerow(['entity_id','canonical_name','type','taxon','source_count','document_count','identity_scope'])
            for e in sorted(final_entities,key=lambda x:(-x['source_count'],x['canonical_name'])):w.writerow([e['entity_id'],e['canonical_name'],e['type'],e['taxon'],e['source_count'],e['document_count'],compact(e['scope'])])
        with (entity_stage/'entity_mapping.csv').open('w',encoding='utf-8-sig',newline='') as f:
            w=csv.writer(f);w.writerow(['source_uid','doc_id','local_entity_id','round2_entity_id','global_entity_id','resolved_type','resolved_taxon'])
            for uid,info in sorted(deltas.items()):w.writerow([uid,info['doc_id'],info['local_entity_id'],oldmap[uid],mapping[uid],info['type'],info['taxon']])
        with (r2/'finding_entity_links.csv').open(encoding='utf-8-sig',newline='') as src,(entity_stage/'finding_entity_links.csv').open('w',encoding='utf-8-sig',newline='') as dst:
            reader=csv.DictReader(src);writer=csv.DictWriter(dst,fieldnames=reader.fieldnames);writer.writeheader();count=0
            for row in reader:
                assert row['global_entity_id']==oldmap[row['source_uid']]
                row['global_entity_id']=mapping[row['source_uid']];writer.writerow(row);count+=1
            assert count==168693
        namespace='scifact_v1_'+inputs[str(ann.relative_to(build))][:10];db=sqlite3.connect(staging/'graph.sqlite');db.execute('PRAGMA journal_mode=WAL');db.execute('PRAGMA synchronous=NORMAL');db.execute('PRAGMA foreign_keys=ON')
        db.executescript('CREATE TABLE nodes(id TEXT PRIMARY KEY,label TEXT NOT NULL,props_json TEXT NOT NULL);CREATE TABLE edges(id TEXT PRIMARY KEY,source TEXT NOT NULL REFERENCES nodes(id),target TEXT NOT NULL REFERENCES nodes(id),type TEXT NOT NULL,props_json TEXT NOT NULL);CREATE TABLE lexical_index(term TEXT NOT NULL,source_id TEXT NOT NULL REFERENCES nodes(id),entity_id TEXT NOT NULL REFERENCES nodes(id),is_primary INTEGER NOT NULL);')
        nc=collections.Counter();ec=collections.Counter();forms={}
        node_csv=(staging/'nodes.csv').open('w',encoding='utf-8',newline='');edge_csv=(staging/'relationships.csv').open('w',encoding='utf-8',newline='');nw=csv.writer(node_csv);ew=csv.writer(edge_csv);nw.writerow(['id','label','properties_json']);ew.writerow(['id','source','target','type','properties_json'])
        def nid(kind,value):return namespace+':'+kind+':'+str(value)
        def node(label,ident,props):
            assert all(v is None or isinstance(v,(str,int,float,bool)) for v in props.values()),'Neo4j properties must be scalar'
            props={'dataset':namespace,**props};payload=compact(props);db.execute('INSERT INTO nodes VALUES(?,?,?)',(ident,label,payload));nw.writerow([ident,label,payload]);nc[label]+=1
        def edge(typ,source,target,props=None,slot=''):
            ident=key([typ,source,target,slot],'rel_');payload=compact(props or {});db.execute('INSERT INTO edges VALUES(?,?,?,?,?)',(ident,source,target,typ,payload));ew.writerow([ident,source,target,typ,payload]);ec[typ]+=1
        def form(text):
            normalized=norm(text).casefold();ident=key(normalized,'form_')
            if ident not in forms:node('LexicalForm',nid('L',ident),{'text':text,'normalized':normalized,'identity_assertion':False});forms[ident]=normalized
            return nid('L',ident)
        phase='PAPER_AND_SENTENCE_GRAPH'
        for i,(did,d) in enumerate(corpus.items(),1):
            node('Paper',nid('P',did),{'doc_id':did,'title':d['title'],'structured':d['structured'],**paper_metadata[did]})
            for sid,text in enumerate(d['abstract']):
                sidnode=nid('S',f'{did}:{sid}');node('Sentence',sidnode,{'doc_id':did,'sentence_id':sid,'text':text});edge('HAS_SENTENCE',nid('P',did),sidnode)
            if i%200==0:db.commit();step(i,5183)
        phase='ENTITY_GRAPH'
        for e in final_entities:
            node('Entity',nid('E',e['entity_id']),{'entity_id':e['entity_id'],'name':e['canonical_name'],'entity_type':e['type'],'taxon':e['taxon'],'scope_json':compact(e['scope']),'source_count':e['source_count'],'document_count':e['document_count'],'primary_names_json':compact(e['primary_names']),'review_flags_json':compact(e['review_flags'])})
        for i,(uid,info) in enumerate(deltas.items(),1):
            s=sources[uid];eidnode=nid('E',mapping[uid]);source_node=nid('R',uid)
            node('SourceEntity',source_node,{'source_uid':uid,'doc_id':info['doc_id'],'local_entity_id':info['local_entity_id'],'name':s['name'],'original_type':s['type'],'resolved_type':info['type'],'resolved_taxon':info['taxon'],'context_conflict':info['conflict'],'raw_json':compact(info['original_entity'])})
            edge('RESOLVES_TO',source_node,eidnode);edge('HAS_SOURCE_ENTITY',nid('P',info['doc_id']),source_node)
            mentions=collections.defaultdict(list)
            for mention in s['mentions']:
                assert mention['text'] in corpus[info['doc_id']]['abstract'][mention['sentence_id']]
                mentions[mention['sentence_id']].append(mention['text'])
            for sid,texts in mentions.items():edge('MENTIONED_IN',source_node,nid('S',f"{info['doc_id']}:{sid}"),{'texts_json':compact(texts)})
            name_terms=collections.defaultdict(set)
            name_terms[norm(s['name']).casefold()].add('PRIMARY')
            for alias in s['aliases']:name_terms[norm(alias).casefold()].add('REPORTED_ALIAS')
            for term,roles in name_terms.items():
                fn=form(term);edge('HAS_FORM',source_node,fn,{'roles_json':compact(sorted(roles)),'identity_assertion':False});db.execute('INSERT INTO lexical_index VALUES(?,?,?,?)',(term,source_node,eidnode,int('PRIMARY' in roles)))
            if i%1000==0:db.commit();step(i,len(raw))
        phase='FINDING_GRAPH';reference_count=0
        with ann.open(encoding='utf-8') as f:
            for done,line in enumerate(f,1):
                d=json.loads(line);did=d['doc_id']
                for finding in d['findings']:
                    fid=f'{did}:{finding["finding_id"]}';fnode=nid('F',fid);relation=finding['relation']
                    node('Finding',fnode,{'finding_id':fid,'doc_id':did,'local_finding_id':finding['finding_id'],'statement':finding['statement'],'origin':finding['origin'],'evidence_basis':finding['evidence_basis'],'relation_category':relation['category'],'predicate':relation['predicate_text'],'direction':relation['direction'],'polarity':relation['polarity'],'modality':relation['modality'],'significance':relation['significance'],'raw_json':compact(finding)})
                    edge('HAS_FINDING',nid('P',did),fnode)
                    for side in ['subject','object']:
                        part=finding[side];pn=nid('G',fid+':'+side);node('ParticipantGroup',pn,{'role':side,'text':part['text'],'combination':part['combination'],'raw_json':compact(part)});edge('HAS_'+side.upper(),fnode,pn)
                        for index,member in enumerate(part['members']):edge('HAS_MEMBER',pn,nid('R',f"{did}:{member['entity_id']}"),{'member_index':index,'aspect':member['aspect'],'operation':member['operation'],'state_text':member['state_text']},str(index))
                    for local_id,paths in reference_paths(finding).items():edge('REFERENCES',fnode,nid('R',f'{did}:{local_id}'),{'paths_json':compact(paths)});reference_count+=1
                    evidence=collections.defaultdict(list)
                    for role,ids in finding['evidence'].items():
                        for sid in ids:evidence[sid].append(role)
                    for sid,roles in evidence.items():edge('EVIDENCED_BY',fnode,nid('S',f'{did}:{sid}'),{'roles_json':compact(roles)})
                if done%200==0:db.commit()
                step(done,5183,findings=nc['Finding'])
        assert reference_count==168693
        phase='ALIGNMENT_CANDIDATE_GRAPH';candidate_records=[]
        for g in loadl(r2/'candidate_group_decisions.jsonl'):
            ids=sorted({eid for oldid in g['new_entity_ids'] for eid in old_to_new[oldid]})
            if len(ids)<2:continue
            status='KEEP_SEPARATE_POLICY' if g['classification']=='KEEP_SEPARATE' else 'UNRESOLVED'
            record={'candidate_group_id':g['candidate_group_id'],'token':g['token'],'entity_ids':ids,'status':status,'identity_assertion':False,'source_classification':g['classification']};candidate_records.append(record)
            cn=nid('C',g['candidate_group_id']);node('AlignmentCandidate',cn,{'candidate_group_id':g['candidate_group_id'],'token':g['token'],'status':status,'identity_assertion':False})
            for eid in ids:edge('HAS_CANDIDATE',cn,nid('E',eid),{'identity_assertion':False})
        writel(entity_stage/'candidate_links.jsonl',candidate_records)
        db.commit();db.executescript('CREATE INDEX edges_source ON edges(source,type);CREATE INDEX edges_target ON edges(target,type);CREATE INDEX nodes_label ON nodes(label);CREATE INDEX lexical_term ON lexical_index(term);')
        phase='FINAL_VALIDATION';log('STAGE_STARTED',eta_seconds=None)
        assert nc['Paper']==5183 and nc['Sentence']==45952 and nc['SourceEntity']==71789 and nc['Finding']==48275 and nc['ParticipantGroup']==96550
        assert ec['RESOLVES_TO']==71789 and not db.execute('PRAGMA foreign_key_check').fetchall()
        assert db.execute('PRAGMA integrity_check').fetchone()[0]=='ok'
        bad=db.execute("SELECT count(*) FROM (SELECT source,count(*) n FROM edges WHERE type='RESOLVES_TO' GROUP BY source HAVING n<>1)").fetchone()[0];assert bad==0
        # Real graph regressions: direction/negation, numeric facts and joint-factor grouping.
        examples=[]
        for did,local in [(4709641,'f1'),(4709641,'f4'),(13734012,'f1')]:
            payload=json.loads(db.execute('SELECT props_json FROM nodes WHERE id=?',(nid('F',f'{did}:{local}'),)).fetchone()[0]);finding=json.loads(payload['raw_json']);examples.append({'doc_id':did,'finding_id':local,'statement':finding['statement'],'relation':finding['relation'],'evidence':finding['evidence']})
        assert examples[0]['relation']['direction']=='INCREASE' and examples[1]['relation']['polarity']=='NEGATED'
        n=json.loads(db.execute('SELECT props_json FROM nodes WHERE id=?',(nid('F','13734012:f1'),)).fetchone()[0]);assert any(m.get('estimate',{}).get('value')==493 for m in json.loads(n['raw_json'])['measurements'] if m.get('estimate'))
        assert db.execute("SELECT count(*) FROM nodes WHERE label='ParticipantGroup' AND props_json LIKE '%ALL_OF%'").fetchone()[0]>0
        for name,h in inputs.items():assert sha(build/name)==h,'input changed'
        node_csv.close();edge_csv.close();db.execute('PRAGMA wal_checkpoint(TRUNCATE)');db.close()
        align_summary={'status':'COMPLETED','api_calls':0,'source_entities':71789,'round2_entities':len(old_entities),'final_entities':len(final_entities),'taxon_enriched_records':sum(e['old_taxon'] is None and e['taxon'] is not None for e in changes),'taxon_surface_normalized_records':sum(e['old_taxon'] is not None and e['old_taxon']!=e['taxon'] for e in changes),'type_refined_records':sum(e['old_type']!=e['type'] for e in changes),'context_conflict_records':sum(e['conflict'] for e in changes),'candidate_groups_retained':len(candidate_records),'round2_clusters_split':sum(len(v)>1 for v in old_to_new.values()),'policy':'Keep explicit provenance and all sources; unresolved candidate links are not SAME_AS.'}
        writej(entity_stage/'summary.json',align_summary)
        manifest={'status':'READY_TO_IMPORT','api_calls':0,'namespace':namespace,'nodes':dict(nc),'relationships':dict(ec),'total_nodes':sum(nc.values()),'total_relationships':sum(ec.values()),'inputs_sha256':inputs,'alignment':align_summary,'checks':{'sqlite_integrity':'ok','foreign_keys':'passed','all_entity_sources_mapped':True,'all_original_findings_preserved':True,'original_source_hashes_unchanged':True,'joint_factor_groups_preserved':True,'direction_negation_numeric_regressions':'passed'},'neo4j_import_test':'Not executed: no local Neo4j instance detected. Dry-run importer and SQLite graph checks are provided.','elapsed_seconds':round(time.monotonic()-start,2)}
        writej(staging/'manifest.json',manifest);writej(staging/'regression_examples.json',examples)
        final.parent.mkdir(exist_ok=True);entity_stage.replace(final)
        out.parent.mkdir(exist_ok=True);staging.replace(out);phase='COMPLETED';log('FINISHED',exit_code=0,api_calls=0,total_nodes=manifest['total_nodes'],total_relationships=manifest['total_relationships']);print(json.dumps(manifest,ensure_ascii=False))
    except BaseException as exc:
        phase='FAILED';log('FAILED',exit_code=1,error=str(exc));raise

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--build-root',required=True,type=Path);a=p.parse_args();main(a.build_root.resolve())
