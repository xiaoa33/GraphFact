"""Offline entity aggregation. Standard library only; no credentials or network."""
import argparse, collections, csv, datetime, hashlib, json, os, re, shutil, time, unicodedata
from pathlib import Path

SENSITIVE={'GENE','PROTEIN','GENE_OR_PROTEIN','RNA','GENETIC_VARIANT','CELL'}
LOCAL={'POPULATION','OTHER'}
TAXA={
 'human':'Homo sapiens','humans':'Homo sapiens','homo sapiens':'Homo sapiens',
 'mouse':'Mus musculus','mice':'Mus musculus','mus musculus':'Mus musculus',
 'rat':'Rattus norvegicus','rats':'Rattus norvegicus','rattus norvegicus':'Rattus norvegicus',
}

def norm(s):
    return re.sub(r'\s+',' ',unicodedata.normalize('NFC',s or '')).strip()
def taxon(s):
    t=norm(s)
    return TAXA.get(t.casefold(),t.casefold()) if t else None
def namekey(name,kind):
    t=norm(name)
    return TAXA.get(t.casefold(),t) if kind=='ORGANISM' else t
def sha(path):
    h=hashlib.sha256()
    with path.open('rb') as f:
        for chunk in iter(lambda:f.read(1048576),b''):h.update(chunk)
    return h.hexdigest()
def identity(value,prefix):
    return prefix+hashlib.sha256(json.dumps(value,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()[:20]
def write_json(path,value):
    path.write_text(json.dumps(value,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
def write_jsonl(path,rows):
    with path.open('w',encoding='utf-8') as f:
        for row in rows:f.write(json.dumps(row,ensure_ascii=False)+'\n')
def refs(value):
    result=set()
    if isinstance(value,dict):
        for k,v in value.items():
            if k=='entity_id' and isinstance(v,str):result.add(v)
            elif k in ('entity_ids','reference_entity_ids') and isinstance(v,list):result.update(v)
            else:result.update(refs(v))
    elif isinstance(value,list):
        for v in value:result.update(refs(v))
    return result

class Union:
    def __init__(self,n):self.parent=list(range(n))
    def find(self,a):
        while self.parent[a]!=a:
            self.parent[a]=self.parent[self.parent[a]];a=self.parent[a]
        return a
    def union(self,a,b):
        a,b=self.find(a),self.find(b)
        if a!=b:self.parent[max(a,b)]=min(a,b)

def scope_for(did,e,flags):
    kind=e['type'];organism=taxon(e.get('organism_text'))
    # A population denotes actual participants, not a universal patient entity.
    if kind in LOCAL:return ('DOCUMENT',str(did),organism or '')
    if 'AMBIGUOUS_ENTITY' in flags:return ('DOCUMENT_AMBIGUOUS',str(did),organism or '')
    if kind in SENSITIVE:
        if organism is None:return ('DOCUMENT_UNKNOWN_TAXON',str(did),'')
        # Do not flatten multi-species/ambiguous provenance into one species.
        if re.search(r'\b(and|or|unknown|unspecified)\b|[/;,]',organism):return ('DOCUMENT_COMPLEX_TAXON',str(did),organism)
    return ('SHARED',organism or '')

def main(input_path,root):
    root.mkdir(parents=True,exist_ok=True)
    destination=root/'results'
    if destination.exists():raise RuntimeError('results already exists; choose a new --out folder instead of overwriting')
    stage=root/('.building_'+str(os.getpid()));stage.mkdir()
    started=time.monotonic();last_beat=started;phase='INITIALIZING'
    progress_stream=(root/'progress.log').open('a',encoding='utf-8')
    def log(event,**kw):
        record={'time':datetime.datetime.now().astimezone().isoformat(timespec='seconds'),'event':event,'phase':phase,**kw}
        progress_stream.write(json.dumps(record,ensure_ascii=False)+'\n');progress_stream.flush()
    log('STARTED',pid=os.getpid(),input=str(input_path),output=str(destination),api_calls=0,total_documents=5183)
    try:
        source_hash=sha(input_path)
        phase='READING_AND_COLLECTING';raw=[];doc_ids=set();finding_count=0;raw_uids=set();links=0
        with input_path.open(encoding='utf-8') as stream:
            for line in stream:
                doc=json.loads(line);did=doc['doc_id'];assert did not in doc_ids,'duplicate document';doc_ids.add(did)
                entities={e['entity_id']:e for e in doc['entities']};assert len(entities)==len(doc['entities'])
                uses=collections.defaultdict(set);flags=collections.defaultdict(set)
                for finding in doc['findings']:
                    finding_count+=1
                    for eid in refs(finding):
                        assert eid in entities,(did,eid,'unresolved entity reference')
                        uses[eid].add(finding['finding_id']);flags[eid].update(finding.get('review_flags',[]))
                for e in doc['entities']:
                    eid=e['entity_id'];uid=f'{did}:{eid}';assert uid not in raw_uids;raw_uids.add(uid)
                    assert norm(e['name']),'empty name'
                    scope=scope_for(did,e,flags[eid]);links+=len(uses[eid])
                    raw.append({'source_uid':uid,'doc_id':did,'local_entity_id':eid,'name':e['name'],'normalized_name':namekey(e['name'],e['type']),'type':e['type'],'organism_text':e.get('organism_text'),'normalized_taxon':taxon(e.get('organism_text')),'aliases':e.get('aliases',[]),'mentions':e.get('mentions',[]),'finding_ids':sorted(uses[eid]),'review_flags':sorted(flags[eid]),'merge_scope':list(scope)})
                done=len(doc_ids);pct=100*done/5183;fill=int(30*done/5183)
                log('PROGRESS',completed=done,total=5183,percent=round(pct,2),bar='['+'#'*fill+'-'*(30-fill)+']',entities_collected=len(raw),eta_seconds=round((time.monotonic()-started)*(5183-done)/done));last_beat=time.monotonic()
        assert len(doc_ids)==5183,(len(doc_ids),'unexpected document count')
        phase='EXACT_NAME_MERGING';u=Union(len(raw));keys={};exact_unions=0;alias_edges=[];alias_unions=0
        for i,e in enumerate(raw):
            key=(e['normalized_name'],e['type'],tuple(e['merge_scope']))
            if key in keys:u.union(i,keys[key]);exact_unions+=1
            else:keys[key]=i
        # Explicit alias merging is allowed only within identity-compatible scope.
        # Tokens shared by several distinct primary names are ambiguous, not merge evidence.
        token_owners=collections.defaultdict(set);primary=collections.defaultdict(list)
        for i,e in enumerate(raw):
            scope=tuple(e['merge_scope']);base=(e['type'],scope)
            primary[(e['normalized_name'],*base)].append(i)
            for text in [e['name'],*e['aliases']]:
                token_owners[(namekey(text,e['type']),*base)].add(e['normalized_name'])
        phase='EXPLICIT_ALIAS_MERGING'
        for i,e in enumerate(raw):
            scope=tuple(e['merge_scope'])
            for alias in sorted(set(e['aliases'])):
                token=namekey(alias,e['type']);key=(token,e['type'],scope)
                targets=primary.get(key,[])
                if not targets or token==e['normalized_name']:continue
                # Short acronyms and document-scoped records remain candidates.
                # An annotated alias can be a context-specific shorthand (e.g.
                # invasive cancers for cervical cancer), not global identity.
                # Retain all aliases, but never merge different primary names.
                allowed=False
                for j in targets[:1]:
                    alias_edges.append({'source':e['source_uid'],'target':raw[j]['source_uid'],'alias':alias,'auto_merge_allowed':allowed})
                    if allowed and u.find(i)!=u.find(j):u.union(i,j);alias_unions+=1
        grouped=collections.defaultdict(list)
        for i in range(len(raw)):grouped[u.find(i)].append(i)
        mapping={};canonical=[]
        for indexes in grouped.values():
            members=[raw[i] for i in indexes];types={e['type'] for e in members};scopes={tuple(e['merge_scope']) for e in members}
            assert len(types)==len(scopes)==1,'unsafe transitive merge'
            names=collections.Counter(e['name'] for e in members)
            display=sorted(names,key=lambda n:(-names[n],len(n),n))[0]
            norm_names=sorted({e['normalized_name'] for e in members});kind=next(iter(types));scope=next(iter(scopes))
            gid=identity([kind,list(scope),norm_names],'ent_')
            aliases=sorted({a for e in members for a in [e['name'],*e['aliases']] if a and a!=display})
            methods=['EXACT_NAME_TYPE_SCOPE'] if len(members)>1 else ['SINGLE_RECORD']
            if len(norm_names)>1:methods.append('EXPLICIT_ALIAS')
            if kind=='ORGANISM' and len({norm(e['name']) for e in members})>1:methods.append('EXPLICIT_TAXON_SURFACE_NORMALIZATION')
            canonical.append({'entity_id':gid,'canonical_name':display,'type':kind,'normalized_names':norm_names,'aliases':aliases,'normalized_taxon':members[0]['normalized_taxon'],'merge_scope':list(scope),'merge_methods':methods,'source_count':len(members),'document_count':len({e['doc_id'] for e in members}),'source_uids':sorted(e['source_uid'] for e in members),'review_flags':sorted({flag for e in members for flag in e['review_flags']}),'finding_reference_count':sum(len(e['finding_ids']) for e in members)})
            for e in members:mapping[e['source_uid']]=gid
        canonical.sort(key=lambda e:e['entity_id']);assert len({e['entity_id'] for e in canonical})==len(canonical)
        assert len(mapping)==len(raw)
        phase='CANDIDATE_GROUPING';buckets=collections.defaultdict(lambda:collections.defaultdict(set))
        for e in raw:
            gid=mapping[e['source_uid']]
            for value in [e['name'],*e['aliases']]:
                token=norm(value).casefold()
                if token:buckets[token][gid].add(e['source_uid'])
        c_by_id={e['entity_id']:e for e in canonical};candidates=[]
        for token,owners in sorted(buckets.items()):
            if len(owners)<2:continue
            ids=sorted(owners);items=[c_by_id[i] for i in ids];reasons=[]
            if len({e['type'] for e in items})>1:reasons.append('CROSS_TYPE_DO_NOT_AUTO_MERGE')
            taxa={e['normalized_taxon'] for e in items if e['normalized_taxon']}
            if len(taxa)>1:reasons.append('EXPLICIT_TAXON_CONFLICT_DO_NOT_AUTO_MERGE')
            if any(e['merge_scope'][0]=='DOCUMENT_UNKNOWN_TAXON' for e in items):reasons.append('UNKNOWN_TAXON')
            if any(e['merge_scope'][0] in ('DOCUMENT','DOCUMENT_AMBIGUOUS','DOCUMENT_COMPLEX_TAXON') for e in items):reasons.append('DOCUMENT_OR_AMBIGUOUS_SCOPE')
            if len({n for e in items for n in e['normalized_names']})>1:reasons.append('ALIAS_OR_CASE_VARIANT')
            if len(token)<4:reasons.append('SHORT_NAME_OR_ALIAS')
            candidates.append({'candidate_group_id':identity(token,'cand_'),'token':token,'entity_ids':ids,'entity_count':len(ids),'source_record_count':sum(len(v) for v in owners.values()),'reasons':reasons or ['REQUIRES_REVIEW'],'action':'KEEP_SEPARATE; candidate grouping is not an identity assertion'})
        phase='EXPORTING';log('STAGE_STARTED',entities=len(canonical),candidate_groups=len(candidates),eta_seconds=None)
        write_jsonl(stage/'entities_raw.jsonl',raw)
        write_jsonl(stage/'entities.jsonl',canonical)
        write_jsonl(stage/'candidate_groups.jsonl',candidates)
        with (stage/'entity_mapping.csv').open('w',encoding='utf-8-sig',newline='') as f:
            w=csv.writer(f);w.writerow(['source_uid','doc_id','local_entity_id','global_entity_id','original_name','type','organism_text','merge_scope'])
            for e in raw:w.writerow([e['source_uid'],e['doc_id'],e['local_entity_id'],mapping[e['source_uid']],e['name'],e['type'],e['organism_text'],json.dumps(e['merge_scope'],ensure_ascii=False)])
        with (stage/'entities.csv').open('w',encoding='utf-8-sig',newline='') as f:
            w=csv.writer(f);w.writerow(['entity_id','canonical_name','type','normalized_taxon','source_count','document_count','aliases','merge_methods','review_flags'])
            for e in sorted(canonical,key=lambda e:(-e['source_count'],e['canonical_name'])):w.writerow([e['entity_id'],e['canonical_name'],e['type'],e['normalized_taxon'],e['source_count'],e['document_count'],json.dumps(e['aliases'],ensure_ascii=False),';'.join(e['merge_methods']),';'.join(e['review_flags'])])
        # Full downstream finding-to-global-entity linkage, retaining document/finding IDs.
        with (stage/'finding_entity_links.csv').open('w',encoding='utf-8-sig',newline='') as f:
            w=csv.writer(f);w.writerow(['doc_id','finding_id','source_uid','global_entity_id'])
            for e in raw:
                for fid in e['finding_ids']:w.writerow([e['doc_id'],fid,e['source_uid'],mapping[e['source_uid']]])
        assert sha(input_path)==source_hash,'input changed during aggregation'
        stats={'status':'COMPLETED','documents':len(doc_ids),'findings':finding_count,'raw_entities':len(raw),'aggregated_entities':len(canonical),'reduction':len(raw)-len(canonical),'exact_name_unions':exact_unions,'explicit_alias_unions':alias_unions,'candidate_groups':len(candidates),'finding_entity_links':links,'raw_type_counts':dict(collections.Counter(e['type'] for e in raw)),'aggregated_type_counts':dict(collections.Counter(e['type'] for e in canonical)),'scope_counts':dict(collections.Counter(e['merge_scope'][0] for e in canonical)),'api_calls':0,'elapsed_seconds':round(time.monotonic()-started,2),'input_path':str(input_path),'input_sha256':source_hash,'code_sha256':sha(Path(__file__)),'validation':{'all_documents_read':True,'local_entity_ids_unique':True,'all_finding_entity_references_resolved':True,'every_source_has_exactly_one_global_mapping':True,'no_cross_type_or_scope_merge':True,'global_ids_unique':True,'input_unchanged':True},'limitations':['Entity identity remains rule-based; exact name does not guarantee semantic identity.','Unknown-taxon molecular/cell entities are not merged across papers.','Candidate groups are not merged entities or asserted equivalence.','Findings, source annotations, and API outputs were not rewritten.']}
        write_json(stage/'summary.json',stats)
        write_json(stage/'rules.json',{'name_normalization':'Unicode NFC + trim/collapse whitespace; preserve case, punctuation, Greek letters, digits and mutation positions','taxon_surface_map':TAXA,'taxon_source':'Only entity.organism_text; no species inferred from host, disease or common sense','species_sensitive_types':sorted(SENSITIVE),'document_scoped_types':sorted(LOCAL),'alias_rule':'Preserve annotated aliases and generate candidate groups; do not automatically merge different primary names. Aliases can be context-specific shorthand rather than global identity.','casefold_role':'Candidate generation only, except explicit taxon spelling map','ambiguity_rule':'AMBIGUOUS_ENTITY forces document scope','global_id':'sha256(type, scope, normalized primary-name component) first 20 hex; not an external ontology ID'})
        report=['# 零API实体汇总结果','',f'读取 {len(doc_ids):,} 篇论文、{finding_count:,} 条发现，收集 {len(raw):,} 条文档内实体记录，保守汇总为 {len(canonical):,} 个实体，减少 {len(raw)-len(canonical):,} 条重复记录。',f'API调用：0。耗时：{stats["elapsed_seconds"]}秒。','',f'保留 {len(candidates):,} 组候选关联，未把候选关系当作同一实体。','', '## 文件', '', '- entities.csv：便于人工浏览的实体表，按来源数量排序。','- entities.jsonl：汇总实体及别名、来源、合并规则。','- entities_raw.jsonl：原始文档实体记录、mentions、发现引用和警告。','- entity_mapping.csv：每个doc_id + local_entity_id对应的全局实体ID。','- finding_entity_links.csv：研究发现到汇总实体的完整连接；包含主宾语及条件等引用，具体角色仍以原始Finding为准。','- candidate_groups.jsonl：同名/别名/大小写等关联候选；reason说明为何未合并。','- summary.json / rules.json：计数、来源哈希、校验结论与准确规则。','', '## 保守边界', '', '基因、蛋白、GENE_OR_PROTEIN、RNA、变异和细胞缺少明确物种时不跨论文合并；POPULATION、OTHER及带实体歧义标记的记录保留文档范围。不同类型、物种和变异名不做模糊合并；基因与蛋白不相互合并。只对human/humans/Homo sapiens等少量明确物种写法作固定归一，不从实验宿主推断实体来源。', '', '名称一致、原文明示别名和类型/来源范围是规则证据，不是新的人工金标准。原文实体及发现保持不变，后续可调整映射而无需重新调用API。']
        report.extend(['','不同主名称之间的原文别名只用于候选分组，不自动合并，避免把带组织、疾病亚型、浓度等限定的名称与泛称合并。'])
        (stage/'汇总说明.md').write_text('\n'.join(report)+'\n',encoding='utf-8')
        stage.replace(destination);phase='COMPLETED';log('FINISHED',exit_code=0,completed=len(doc_ids),total=len(doc_ids),percent=100,raw_entities=len(raw),aggregated_entities=len(canonical),api_calls=0,results=str(destination));print(json.dumps(stats,ensure_ascii=False))
    except BaseException as exc:
        phase='FAILED';log('FAILED',exit_code=1,error=str(exc));raise

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--input',required=True,type=Path);p.add_argument('--out',required=True,type=Path);a=p.parse_args();main(a.input.resolve(),a.out.resolve())
