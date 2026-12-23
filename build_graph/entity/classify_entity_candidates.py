"""Zero-network candidate adjudication, reversible merging and full mapping export."""
import argparse,collections,csv,datetime,hashlib,itertools,json,re,time,unicodedata
from pathlib import Path

MOLECULAR={'GENE','PROTEIN','GENE_OR_PROTEIN','RNA','GENETIC_VARIANT'}
INFLECTION={
 'axons':'axon','dendrites':'dendrite','arteries':'artery','veins':'vein','capillaries':'capillary',
 'mitochondria':'mitochondrion','nuclei':'nucleus','synapses':'synapse','sera':'serum',
 'neurons':'neuron','macrophages':'macrophage','neutrophils':'neutrophil',
 'fibroblasts':'fibroblast','hepatocytes':'hepatocyte','osteoblasts':'osteoblast',
 'dendritic cells':'dendritic cell','endothelial cells':'endothelial cell',
 't cells':'t cell','b cells':'b cell','tumours':'tumor','tumour':'tumor','tumors':'tumor',
 'metastases':'metastasis',
}
def norm(s):return re.sub(r'\s+',' ',unicodedata.normalize('NFC',s)).strip()
def lexical(s):
    t=norm(s).casefold();return INFLECTION.get(t,t)
def is_acronym(s):return re.fullmatch(r'[A-Z][A-Z0-9]{1,9}',norm(s)) is not None
def initials(s):return ''.join(w if w.isdigit() else w[0] for w in re.findall(r'[A-Za-z]+|\d+',s)).upper()
def case_safe(s):
    words=re.findall(r'[A-Za-z]+',s)
    return bool(words) and any(len(w)>=5 and not w.isupper() for w in words)
def digest(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def readl(p):return [json.loads(l) for l in p.open(encoding='utf-8') if l.strip()]
def writej(p,value):p.write_text(json.dumps(value,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
def writel(p,rows):
    with p.open('w',encoding='utf-8') as f:
        for row in rows:f.write(json.dumps(row,ensure_ascii=False)+'\n')

class Union:
    def __init__(self,ids):self.parents={x:x for x in ids};self.members={x:{x} for x in ids}
    def find(self,x):
        if self.parents[x]!=x:self.parents[x]=self.find(self.parents[x])
        return self.parents[x]
    def merge(self,a,b):
        a,b=self.find(a),self.find(b)
        if a==b:return
        a,b=sorted([a,b]);self.parents[b]=a;self.members[a]|=self.members.pop(b)

def main(root):
    old=root/'results';out=root/'round2';out.mkdir(exist_ok=True)
    if (out/'summary.json').exists():raise RuntimeError('round2 already completed; refusing to overwrite')
    stage=out/'_building';stage.mkdir(exist_ok=False)
    logstream=(out/'progress.log').open('a',encoding='utf-8');start=time.monotonic();phase='INITIALIZING'
    def log(event,**kw):
        logstream.write(json.dumps({'time':datetime.datetime.now().astimezone().isoformat(timespec='seconds'),'phase':phase,'event':event,**kw},ensure_ascii=False)+'\n');logstream.flush()
    log('STARTED',api_calls=0,total_groups=5080,eta_seconds=None)
    input_files=['entities.jsonl','entities_raw.jsonl','candidate_groups.jsonl','entity_mapping.csv','finding_entity_links.csv']
    hashes={n:digest(old/n) for n in input_files}
    try:
        phase='LOADING';entities=readl(old/'entities.jsonl');by={e['entity_id']:e for e in entities};raw=readl(old/'entities_raw.jsonl');candidates=readl(old/'candidate_groups.jsonl')
        uid_old={uid:e['entity_id'] for e in entities for uid in e['source_uids']}
        assert len(uid_old)==len(raw)==71789
        corpus_path=root.parent/'annotation'/'data'/'corpus.jsonl'
        corpus={d['doc_id']:d['abstract'] for d in readl(corpus_path)}
        # Parenthetical definitions, backed by original text, not by model aliases alone.
        phase='LOCAL_DEFINITION_EVIDENCE';definitions=collections.defaultdict(list);meanings=collections.defaultdict(set)
        for e in raw:
            if e['type'] in MOLECULAR|{'OTHER','POPULATION','CHEMICAL'}:continue
            pairs=[];name=norm(e['name'])
            for alias in e['aliases']:
                alias=norm(alias)
                if is_acronym(alias) and not is_acronym(name):pairs.append((alias,name))
                if is_acronym(name) and not is_acronym(alias):pairs.append((name,alias))
            for short,full in pairs:
                if initials(full)!=short:continue
                pattern=re.compile(r'(?<!\w)(?i:'+re.escape(full)+r')\s*\(\s*'+re.escape(short)+r'\s*\)')
                found=[i for i,s in enumerate(corpus[e['doc_id']]) if pattern.search(s)]
                if not found:continue
                scope=tuple(e['merge_scope']);key=(e['type'],scope,short)
                meanings[key].add(lexical(full))
                definitions[(e['type'],scope,short,lexical(full))].append({'doc_id':e['doc_id'],'sentence_ids':found,'source_uid':e['source_uid'],'full_name':full,'abbreviation':short})
        decisions={};pair_groups=collections.defaultdict(list);own_definition_cache={}
        def own_definition(short_entity,short,full):
            k=(short_entity['entity_id'],short,full)
            if k not in own_definition_cache:
                pattern=re.compile(r'(?<!\w)(?i:'+re.escape(full)+r')\s*\(\s*'+re.escape(short)+r'\s*\)')
                missing=[did for did in sorted({int(uid.split(':')[0]) for uid in short_entity['source_uids']}) if not any(pattern.search(s) for s in corpus[did])]
                own_definition_cache[k]=missing
            return own_definition_cache[k]
        def decide(a,b):
            a,b=sorted([a,b]);key=(a,b)
            if key in decisions:return decisions[key]
            x,y=by[a],by[b];tx,ty=x['type'],y['type'];sx,sy=x['merge_scope'],y['merge_scope'];namesx=x['normalized_names'];namesy=y['normalized_names'];proof=[];missing_definition_docs=[]
            action='REVIEW';reason='NO_SUFFICIENT_LOCAL_IDENTITY_EVIDENCE'
            if {tx,ty}=={'GENE','PROTEIN'}:action,reason='KEEP','GENE_AND_PROTEIN_REMAIN_DISTINCT'
            elif tx!=ty:reason='SOURCE_TYPE_DISAGREEMENT'
            elif x['normalized_taxon'] and y['normalized_taxon'] and x['normalized_taxon']!=y['normalized_taxon']:action,reason='KEEP','EXPLICIT_DIFFERENT_TAXA'
            elif tx=='POPULATION':action,reason='KEEP','STUDY_POPULATIONS_REMAIN_SCOPED'
            elif tx=='OTHER':reason='UNSPECIFIED_ENTITY_TYPE'
            elif sx!=sy:
                reason='UNKNOWN_OR_INCOMPATIBLE_PROVENANCE_SCOPE'
            elif sx[0] in ('DOCUMENT_UNKNOWN_TAXON','DOCUMENT_COMPLEX_TAXON','DOCUMENT_AMBIGUOUS'):
                reason='TAXON_OR_ENTITY_AMBIGUITY'
            else:
                # Names must match directly; matching a pooled alias is not enough.
                allowed_case=tx not in MOLECULAR|{'CHEMICAL'}
                fold_equal=any(norm(n).casefold()==norm(m).casefold() for n in namesx for m in namesy)
                lexical_equal=any(lexical(n)==lexical(m) for n in namesx for m in namesy)
                has_words=all(case_safe(n) for n in namesx+namesy)
                if allowed_case and fold_equal and has_words:action,reason='MERGE','CASE_ONLY_NONMOLECULAR_NAME'
                elif allowed_case and lexical_equal and any(norm(n).casefold() in INFLECTION for n in namesx+namesy):action,reason='MERGE','CURATED_INFLECTION_OR_SPELLING'
                else:
                    for n,m in itertools.product(namesx,namesy):
                        for short,full in [(n,m),(m,n)]:
                            if not is_acronym(short):continue
                            k=(tx,tuple(sx),short)
                            if len(meanings.get(k,set()))==1 and lexical(full) in meanings[k]:
                                proof=definitions.get((tx,tuple(sx),short,lexical(full)),[])[:10]
                                short_entity=x if short in namesx else y
                                missing_definition_docs=own_definition(short_entity,short,full)
                                if proof and not missing_definition_docs:action,reason='MERGE','UNIQUE_SOURCE_PARENTHETICAL_ABBREVIATION'
                                elif proof:reason='ABBREVIATION_SOURCE_CONTEXT_INSUFFICIENT'
                    if action!='MERGE':
                        # Extra qualifiers are meaningful; no generic stemming/synonym rule.
                        contain=any(((' '+lexical(n)+' ') in (' '+lexical(m)+' ') or (' '+lexical(m)+' ') in (' '+lexical(n)+' ')) and lexical(n)!=lexical(m) for n in namesx for m in namesy)
                        if contain:action,reason='KEEP','QUALIFIED_AND_GENERAL_NAMES_KEPT_SEPARATE'
                        elif tx in MOLECULAR:reason='MOLECULAR_SYMBOL_NEEDS_CONTEXT'
                        elif tx=='CHEMICAL':reason='CHEMICAL_FORMULATION_OR_SYMBOL_NEEDS_CONTEXT'
            result={'left_entity_id':a,'right_entity_id':b,'left_name':x['canonical_name'],'right_name':y['canonical_name'],'left_type':tx,'right_type':ty,'initial_decision':action,'reason':reason,'source_evidence':proof,'abbreviation_sources_missing_local_definition':missing_definition_docs}
            decisions[key]=result;return result
        phase='PAIR_CLASSIFICATION'
        for i,c in enumerate(candidates,1):
            for a,b in itertools.combinations(sorted(c['entity_ids']),2):
                decide(a,b);pair_groups[(a,b)].append(c['candidate_group_id'])
            pct=100*i/len(candidates);filled=int(30*i/len(candidates));log('PROGRESS',completed=i,total=len(candidates),percent=round(pct,2),bar='['+'#'*filled+'-'*(30-filled)+']',unique_pairs=len(decisions),eta_seconds=round((time.monotonic()-start)*(len(candidates)-i)/i))
        phase='GUARDED_UNION';u=Union(by);blocked_transitive=[]
        for (a,b),d in sorted(list(decisions.items())):
            if d['initial_decision']!='MERGE':continue
            ra,rb=u.find(a),u.find(b)
            if ra==rb:continue
            conflicts=[(x,y) for x in u.members[ra] for y in u.members[rb] if decide(x,y)['initial_decision']=='KEEP']
            if conflicts:
                d['initial_decision']='REVIEW';d['reason']='TRANSITIVE_KEEP_CONFLICT';blocked_transitive.append([a,b]);continue
            u.merge(a,b)
        new_entities=[];old_new={};components=[]
        for ids in u.members.values():
            members=[by[i] for i in sorted(ids)];same_type={e['type'] for e in members};scopes={tuple(e['merge_scope']) for e in members}
            assert len(same_type)==len(scopes)==1
            source_uids=sorted(uid for e in members for uid in e['source_uids']);assert len(set(source_uids))==len(source_uids)
            gid=members[0]['entity_id'] if len(members)==1 else 'ent2_'+hashlib.sha256('|'.join(sorted(ids)).encode()).hexdigest()[:20]
            full=[e for e in members if not is_acronym(e['canonical_name'])];display=sorted(full or members,key=lambda e:(-e['source_count'],e['canonical_name']))[0]['canonical_name']
            new=dict(members[0]);new.update({'entity_id':gid,'canonical_name':display,'normalized_names':sorted({n for e in members for n in e['normalized_names']}),'aliases':sorted({n for e in members for n in [e['canonical_name'],*e['aliases']] if n!=display}),'source_count':len(source_uids),'document_count':len({int(uid.split(':')[0]) for uid in source_uids}),'source_uids':source_uids,'review_flags':sorted({flag for e in members for flag in e['review_flags']}),'finding_reference_count':sum(e['finding_reference_count'] for e in members),'round1_entity_ids':sorted(ids)})
            if len(ids)>1:new['merge_methods']=sorted({e['reason'] for (a,b),e in decisions.items() if a in ids and b in ids and e['initial_decision']=='MERGE'})
            new_entities.append(new)
            for oldid in ids:old_new[oldid]=gid
            if len(ids)>1:components.append({'entity_id':gid,'canonical_name':display,'old_entities':[{'entity_id':e['entity_id'],'name':e['canonical_name']} for e in members],'source_count':len(source_uids),'merge_rules':new['merge_methods']})
        assert len({e['entity_id'] for e in new_entities})==len(new_entities)
        pair_rows=[]
        for key,d in decisions.items():
            if key not in pair_groups:continue
            row=dict(d);row['candidate_group_ids']=pair_groups[key];row['decision']='MERGE' if old_new[key[0]]==old_new[key[1]] else ('KEEP' if d['initial_decision']=='KEEP' else 'REVIEW');pair_rows.append(row)
        pair_by_key={(d['left_entity_id'],d['right_entity_id']):d for d in pair_rows};group_rows=[]
        for c in candidates:
            effective=collections.Counter(pair_by_key[(a,b)]['decision'] for a,b in itertools.combinations(sorted(c['entity_ids']),2));new_ids=sorted({old_new[i] for i in c['entity_ids']})
            label='REVIEW' if effective['REVIEW'] else ('MERGED' if len(new_ids)==1 else 'KEEP_SEPARATE')
            group_rows.append({**c,'classification':label,'new_entity_ids':new_ids,'new_entity_count':len(new_ids),'pair_decision_counts':dict(effective),'contains_merges':bool(effective['MERGE']),'note':'Group may mix merged, retained and unresolved pairs; pair decisions are authoritative.'})
        phase='EXPORT_AND_VALIDATE';log('STAGE_STARTED',old_entities=len(entities),new_entities=len(new_entities),eta_seconds=None)
        new_entities.sort(key=lambda e:e['entity_id']);writel(stage/'entities.jsonl',new_entities);writel(stage/'merge_components.jsonl',components);writel(stage/'candidate_group_decisions.jsonl',group_rows);writel(stage/'candidate_pair_decisions.jsonl',pair_rows)
        for name,label in [('unresolved_groups','REVIEW'),('kept_separate_groups','KEEP_SEPARATE'),('merged_groups','MERGED')]:writel(stage/(name+'.jsonl'),(g for g in group_rows if g['classification']==label))
        with (stage/'entities.csv').open('w',encoding='utf-8-sig',newline='') as f:
            w=csv.writer(f);w.writerow(['entity_id','canonical_name','type','source_count','document_count','round1_entity_count','aliases'])
            for e in sorted(new_entities,key=lambda e:(-e['source_count'],e['canonical_name'])):w.writerow([e['entity_id'],e['canonical_name'],e['type'],e['source_count'],e['document_count'],len(e['round1_entity_ids']),json.dumps(e['aliases'],ensure_ascii=False)])
        with (stage/'candidate_pairs.csv').open('w',encoding='utf-8-sig',newline='') as f:
            w=csv.writer(f);w.writerow(['decision','reason','left_name','right_name','left_type','right_type','left_entity_id','right_entity_id'])
            for d in sorted(pair_rows,key=lambda d:(d['decision'],d['reason'],d['left_name'])):w.writerow([d[k] for k in ['decision','reason','left_name','right_name','left_type','right_type','left_entity_id','right_entity_id']])
        with (stage/'round1_to_round2_mapping.csv').open('w',encoding='utf-8-sig',newline='') as f:
            w=csv.writer(f);w.writerow(['round1_entity_id','round2_entity_id']);w.writerows(sorted(old_new.items()))
        counts={}
        for filename,column in [('entity_mapping.csv','global_entity_id'),('finding_entity_links.csv','global_entity_id')]:
            count=0
            with (old/filename).open(encoding='utf-8-sig',newline='') as src,(stage/filename).open('w',encoding='utf-8-sig',newline='') as dst:
                reader=csv.DictReader(src);writer=csv.DictWriter(dst,fieldnames=reader.fieldnames);writer.writeheader()
                for row in reader:row[column]=old_new[row[column]];writer.writerow(row);count+=1
            counts[filename]=count
        assert counts['entity_mapping.csv']==len(raw)==71789
        assert counts['finding_entity_links.csv']==sum(e['finding_reference_count'] for e in new_entities)==168693
        assert sum(e['source_count'] for e in new_entities)==len(raw)
        assert {uid for e in new_entities for uid in e['source_uids']}==set(uid_old)
        for name,h in hashes.items():assert digest(old/name)==h,'round1 input changed'
        summary={'status':'COMPLETED','api_calls':0,'old_entities':len(entities),'new_entities':len(new_entities),'reduction':len(entities)-len(new_entities),'merge_components':len(components),'candidate_groups':len(candidates),'group_classification':dict(collections.Counter(g['classification'] for g in group_rows)),'unique_candidate_pairs':len(pair_rows),'pair_classification':dict(collections.Counter(d['decision'] for d in pair_rows)),'pair_reason_counts':dict(collections.Counter(d['reason'] for d in pair_rows)),'transitive_merges_blocked':len(blocked_transitive),'parenthetical_definition_records':sum(len(v) for v in definitions.values()),'merged_rule_edge_counts':dict(collections.Counter(d['reason'] for d in pair_rows if d['decision']=='MERGE')),'original_entity_mapping_rows':counts['entity_mapping.csv'],'finding_entity_link_rows':counts['finding_entity_links.csv'],'elapsed_seconds':round(time.monotonic()-start,2),'input_sha256':hashes,'corpus_sha256':digest(corpus_path),'code_sha256':digest(Path(__file__)),'validation':{'all_raw_entities_mapped':True,'no_missing_finding_links':True,'no_cross_type_or_scope_merge':True,'round1_inputs_unchanged':True,'global_ids_unique':True},'limitations':['KEEP is a conservative policy decision, not always proof of biological nonidentity.','Gene/protein ambiguity and missing taxon were not guessed.','Pooled aliases remain source-reported aliases, not globally certified synonyms.','Group classification can contain partial merges; see pair_decision_counts.']}
        writej(stage/'summary.json',summary)
        writej(stage/'rules.json',{'version':'round2-local-rules-2','case_rule':'Same type/scope; non-molecular, non-chemical names with a long ordinary word; primary names differ only in case.','inflections':INFLECTION,'abbreviation_rule':'Original abstract explicitly has full name (ABBR), initials match, only one defined full meaning per type/scope; every source paper represented by the short-name entity must contain this local definition. No molecular, chemical, OTHER or population abbreviation merging.','keep_rules':['explicit different species','gene versus protein','separate study populations','extra name qualifiers preserved'],'review_rules':['other cross-type disagreement','unknown/incompatible species or document scope','OTHER type','unproven alias/symbol equivalence','abbreviation not defined in its own source paper'],'transitive_guard':'Reject a merge if any existing component pair is classified KEEP.','no_changes':['original annotations','round1 results','entity types','entity taxon fields','research findings']})
        for p in stage.iterdir():p.replace(out/p.name)
        stage.rmdir();phase='COMPLETED';log('FINISHED',exit_code=0,api_calls=0,**{k:summary[k] for k in ['old_entities','new_entities','reduction','group_classification','pair_classification']});print(json.dumps(summary,ensure_ascii=False))
    except BaseException as e:
        phase='FAILED';log('FAILED',exit_code=1,error=str(e));raise

if __name__=='__main__':
    a=argparse.ArgumentParser();a.add_argument('--entity-root',required=True,type=Path);args=a.parse_args();main(args.entity_root.resolve())
