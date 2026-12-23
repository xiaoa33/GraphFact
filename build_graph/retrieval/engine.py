"""Latest evidence retrieval engine, consolidated from the tested v3 method.

Inputs: claim text + graph store + existing local FTS indices.
Outputs: ranked papers, graph provenance, candidate sentences and packed context.
No claim labels, gold document IDs, model calls or evaluation code belong here.
"""
import collections
import copy
import json
import math
import re
import unicodedata

CHAR_BUDGET = 48000
WINDOW = 2

def compact(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), sort_keys=True)

STOP = set('the a an is are of in on for to and or with that by as from was were be been not no than at more less have has can do does it its these those this their which where into upon leads lead plays play major role depends responsible rates levels level generation effects effect associated contributes contribute'.split())
GENERIC = {'human', 'humans', 'mice', 'mouse', 'patients', 'cells', 'cell', 'women', 'men', 'neurons', 'risk', 'protein', 'gene', 'cancer'}

def norm(text):
    """Normalize scientific names for retrieval only; never merge entity identities."""
    s = unicodedata.normalize('NFKC', str(text or '')).lower()
    for old, new in [('β', 'beta'), ('α', 'alpha'), ('ε', 'epsilon'), ('κ', 'kappa'), ('γ', 'gamma')]:
        s = s.replace(old, new)
    s = re.sub('\\binterleukin[\\s‐‑–−-]*(\\d+)\\b', 'il\\1', s)
    s = re.sub('\\b(il|brca|apoe|cd|pd|pdl|tlr|irs|mapk|mkp|sod|nlrp|ampk)[\\s‐‑–−-]+(\\d+[a-z]?)\\b', '\\1\\2', s)
    s = re.sub('\\bg(\\d+)\\s*/\\s*m\\b', 'g\\1m', s)
    s = s.replace('leukaemia', 'leukemia').replace('signalling', 'signaling')
    s = re.sub('\\batherosclerotic\\b', 'atherosclerosis', s)
    return ' '.join(re.findall('[a-z0-9]+', s))

def search(index, text):
    """Rank papers, then allocate at most50 Finding candidates without gold inputs."""
    cleaned = norm(text)
    terms = list(dict.fromkeys((t for t in cleaned.split() if t not in STOP and len(t) > 1)))
    terms = terms[:50]
    if not terms:
        terms = ['evidence']
    atoms = set(json.loads(index.execute("SELECT value FROM settings WHERE key='scientific_atoms'").fetchone()[0]))
    anchors = [t for t in terms if t in atoms]
    query = ' OR '.join(('"' + t + '"' for t in terms))
    hits = index.execute('SELECT doc_id,-bm25(paper_fts,0,3,1,0.5,2) FROM paper_fts WHERE paper_fts MATCH ? ORDER BY bm25(paper_fts,0,3,1,0.5,2) LIMIT 200', (query,)).fetchall()
    if not hits:
        raise RuntimeError('No local search candidates')
    word = cleaned.split()
    matches = {}
    for n in range(min(8, len(word)), 0, -1):
        for at in range(len(word) - n + 1):
            form = ' '.join(word[at:at + n])
            if form in GENERIC or len(form) < 3:
                continue
            rows = index.execute('SELECT DISTINCT doc_id FROM forms WHERE form=?', (form,)).fetchall()
            if rows and len(rows) <= 500:
                matches[form] = {r[0] for r in rows}
    escore = collections.defaultdict(float)
    for form, docs in matches.items():
        weight = len(form.split()) * math.log(5184 / (len(docs) + 1))
        for doc in docs:
            escore[doc] += weight
    maxlex = max((v for _, v in hits)) or 1
    maxentity = max(escore.values(), default=1) or 1
    anchor_docs = collections.Counter()
    for atom in anchors:
        for row in index.execute('SELECT doc_id FROM paper_fts WHERE paper_fts MATCH ?', ('"' + atom + '"',)):
            anchor_docs[row[0]] += 1
    ranked = sorted([{'doc_id': doc, 'score': v / maxlex + 0.4 * escore[doc] / maxentity + 0.1 * anchor_docs[doc] / max(1, len(anchors)), 'lexical_score': v, 'entity_match_score': escore[doc], 'title': index.execute('SELECT title FROM papers WHERE doc_id=?', (doc,)).fetchone()[0]} for doc, v in hits], key=lambda p: (-p['score'], p['doc_id']))[:10]
    candidates = {}
    fquery = ' OR '.join(('"' + t + '"' for t in terms))
    for paper in ranked:
        doc = paper['doc_id']
        scored = dict(index.execute('SELECT fid,-bm25(finding_fts,0,0,3,1,2) FROM finding_fts WHERE finding_fts MATCH ? AND doc_id=?', (fquery, doc)).fetchall())
        allf = index.execute('SELECT fid,local_id FROM finding_meta WHERE doc_id=?', (doc,)).fetchall()
        candidates[doc] = sorted(allf, key=lambda p: (-scored.get(p[0], 0), int(p[1][1:]) if p[1][1:].isdigit() else 0))
    chosen = []
    for paper in ranked:
        chosen += [f[0] for f in candidates[paper['doc_id']][:5]]
    for paper in ranked:
        for fid, _ in candidates[paper['doc_id']][5:15]:
            if len(chosen) < 50:
                chosen.append(fid)
    return {'query_text': text, 'normalized_query': cleaned, 'fts_query': query, 'scientific_anchors': anchors, 'matched_entity_forms': sorted(matches), 'ranked_papers': [dict(p, rank=i + 1) for i, p in enumerate(ranked)], 'finding_node_ids': chosen, 'gold_used_in_retrieval': False, 'retrieval_inputs': ['claim text']}

def stripped(obj, names):
    """Deduplicate conditions while preserving distinct values,False and0."""
    if isinstance(obj, list):
        return [stripped(v, names) for v in obj]
    if not isinstance(obj, dict):
        return obj
    result = {}
    for key, value in obj.items():
        if key == 'sentence_ids':
            continue
        if key == 'entity_id':
            result['entity_name'] = names.get(value, value)
        elif key in ('entity_ids', 'reference_entity_ids'):
            result[key.replace('ids', 'names')] = [names.get(v, v) for v in value]
        else:
            result[key] = stripped(value, names)
    result = {k: v for k, v in result.items() if v is not None and (not (isinstance(v, (list, dict, str)) and len(v) == 0))}
    return result

def group(g):
    """Keep participant grouping, operations and full state text."""
    return {'text': g.get('text'), 'combination': g.get('combination'), 'states': [{'operation': m.get('operation'), 'aspect': m.get('aspect'), 'state_text': m.get('state_text')} for m in g.get('members', []) if m.get('operation') or m.get('state_text')]}

def metadata(store, text, base):
    """Build shared condition/comparison pools from graph records."""
    docs = [p['doc_id'] for p in base['ranked_papers']]
    names = collections.defaultdict(dict)
    for row in store.source_entities(docs):
        names[row['doc']][row['local']] = row['name']
    condition_pool = {}
    comparison_pool = {}
    condition_ids = {}
    comparison_ids = {}
    entities = {}
    findings = {}

    def pooled(pool, lookup, doc, value, prefix):
        key = compact([doc, value])
        if key not in lookup:
            ident = prefix + str(len(lookup) + 1)
            lookup[key] = ident
            pool[ident] = {'doc_id': doc, 'value': value}
        return lookup[key]
    for f in base['findings']:
        doc = f['doc_id']
        raw = f['structured_context']
        fid = f'{doc}/{f['finding_id']}'
        for e in f['entities']:
            entities[e['entity_id']] = {k: v for k, v in e.items() if k != 'entity_id'}
        conditions = stripped(raw.get('conditions') or {}, names[doc])
        comparison = stripped(raw.get('comparison') or {}, names[doc])
        findings[fid] = {'doc_id': doc, 'statement': f['statement'], 'relation_category': f['relation_category'], 'direction': f['direction'], 'polarity': f['polarity'], 'origin': f['origin'], 'evidence_basis': f['evidence_basis'], 'subject': group(raw.get('subject') or {}), 'object': group(raw.get('object') or {}), 'condition_ref': pooled(condition_pool, condition_ids, doc, conditions, 'B'), 'comparison_ref': pooled(comparison_pool, comparison_ids, doc, comparison, 'C'), 'entity_ids': [e['entity_id'] for e in f['entities']], 'transitions': f['transitions'], 'evidence_keys': [f'{e['doc_id']}:{e['sentence_id']}' for e in f['evidence']]}
    return {'claim': text, 'papers': [{'doc_id': p['doc_id'], 'title': p['title'], 'rank': p['rank']} for p in base['ranked_papers']], 'sentences': {}, 'findings': findings, 'entities': entities, 'conditions': condition_pool, 'comparisons': comparison_pool, 'retrieval_note': 'Sentence-centered graph evidence; whole paragraphs are not presumed to entail the claim. finding_links record real EVIDENCED_BY edges only. Unlinked/direct/neighbor sentences are independently citable via Paper HAS_SENTENCE, not fabricated Finding links. Conditions with the same content are pooled within each paper; distinct conditions remain separate.'}

def candidates(store, index, text, base):
    """Union real Finding evidence, direct sentence hits and +/-2 neighbors."""
    docs = [p['doc_id'] for p in base['ranked_papers']]
    data = {}
    paper_rank = {p['doc_id']: p['rank'] for p in base['ranked_papers']}
    links = collections.defaultdict(dict)
    for f in base['findings']:
        fid = f'{f['doc_id']}/{f['finding_id']}'
        for e in f['evidence']:
            links[f'{e['doc_id']}:{e['sentence_id']}'][fid] = e['roles']
    for row in store.paper_sentences(docs):
        key = f'{row['paper']}:{row['sid']}'
        data[key] = {'node_id': row['node_id'], 'doc_id': row['paper'], 'sentence_id': row['sid'], 'text': row['text'], 'paper_path_verified': True, 'finding_links': links.get(key, {}), 'channels': set(), 'seed_keys': set(), 'score': 0.0}
    terms = [t for t in dict.fromkeys(norm(text).split()) if t not in STOP and len(t) > 1][:50]
    query = ' OR '.join(('"' + t + '"' for t in terms)) or '"evidence"'
    direct = {}
    direct_seeds = set()
    for doc in docs:
        rows = index.execute('SELECT key,-bm25(sentence_fts,0,0,1) FROM sentence_fts WHERE sentence_fts MATCH ? AND doc_id=? ORDER BY bm25(sentence_fts,0,0,1) LIMIT 8', (query, doc)).fetchall()
        for i, (key, score) in enumerate(rows):
            if key in data:
                direct[key] = score
            if i < 4 and key in data:
                direct_seeds.add(key)
    maximum = max(direct.values(), default=1) or 1
    seeds = set(links) | direct_seeds
    for key in seeds:
        if key not in data:
            raise RuntimeError('Finding evidence is missing its Paper-HAS_SENTENCE path')
        row = data[key]
        if key in links:
            row['channels'].add('FINDING_EVIDENCE')
        if key in direct_seeds:
            row['channels'].add('DIRECT_SENTENCE')
        section = index.execute('SELECT section FROM sentences WHERE key=?', (key,)).fetchone()[0]
        result_role = any(('result_sentence_ids' in roles for roles in row['finding_links'].values()))
        row['score'] = direct.get(key, 0) / maximum + 0.15 / paper_rank[row['doc_id']] + (0.1 if result_role else 0) + (0.08 if section == 'conclusion' else 0.03 if section == 'result' else 0)
        row['section'] = section
    candidate_keys = set(seeds)
    blocks = []
    for key in sorted(seeds, key=lambda k: (-data[k]['score'], data[k]['doc_id'], data[k]['sentence_id'])):
        row = data[key]
        neighbors = []
        for sid in range(row['sentence_id'] - WINDOW, row['sentence_id'] + WINDOW + 1):
            neighbor = f'{row['doc_id']}:{sid}'
            if neighbor not in data:
                continue
            candidate_keys.add(neighbor)
            neighbors.append(neighbor)
            if neighbor != key:
                data[neighbor]['channels'].add('NEIGHBOR_CONTEXT')
                data[neighbor]['seed_keys'].add(key)
        blocks.append({'seed': key, 'doc_id': row['doc_id'], 'score': row['score'], 'sentence_keys': neighbors})
    output = {}
    for key in sorted(candidate_keys, key=lambda k: (data[k]['doc_id'], data[k]['sentence_id'])):
        r = data[key]
        r['channels'] = sorted(r['channels'])
        r['seed_keys'] = sorted(r['seed_keys'])
        r['retrieval_role'] = 'seed' if key in seeds else 'neighbor_context'
        output[key] = r
    return (output, blocks)

def pack(meta, candidate, blocks, budget=CHAR_BUDGET):
    """Prioritize source sentences within48k characters, then add graph descriptions."""
    packet = {**meta, 'sentences': {}, 'findings': {}, 'entities': {}, 'conditions': {}, 'comparisons': {}}
    dropped = []
    picked = []
    docs = [p['doc_id'] for p in meta['papers']]
    sentence_budget = int(budget * 0.75)

    def rendered(row):
        return {'node_id': row['node_id'], 'doc_id': row['doc_id'], 'sentence_id': row['sentence_id'], 'text': row['text'], 'paper_path_verified': True, 'finding_links': {}, 'retrieval_role': row['retrieval_role'], 'channels': row['channels']}

    def sync(ctx):
        for fid, f in ctx['findings'].items():
            f['evidence_keys'] = [key for key in meta['findings'][fid]['evidence_keys'] if key in ctx['sentences']]
        for key, s in ctx['sentences'].items():
            s['finding_links'] = {fid: roles for fid, roles in candidate[key]['finding_links'].items() if fid in ctx['findings']}

    def attempt(block, limit):
        missing = [k for k in block['sentence_keys'] if k not in packet['sentences']]
        if not missing:
            return
        for k in missing:
            packet['sentences'][k] = rendered(candidate[k])
        sync(packet)
        chars = len(compact(packet))
        if chars > limit:
            for k in missing:
                del packet['sentences'][k]
            sync(packet)
            dropped.append({'seed': block['seed'], 'reason': 'CHARACTER_BUDGET', 'new_sentence_keys': missing})
            return
        picked.append(block['seed'])
    bydoc = {doc: [b for b in blocks if b['doc_id'] == doc] for doc in docs}
    for doc in docs:
        if bydoc[doc]:
            attempt(bydoc[doc][0], sentence_budget)
    for block in blocks:
        attempt(block, sentence_budget)
    fids = []
    for position in range(2):
        for doc in docs:
            eligible = [fid for fid, f in meta['findings'].items() if f['doc_id'] == doc and any((k in packet['sentences'] for k in f['evidence_keys']))]
            if position < len(eligible):
                fids.append(eligible[position])
    metadata_dropped = []
    for fid in fids:
        trial = copy.deepcopy(packet)
        f = copy.deepcopy(meta['findings'][fid])
        trial['findings'][fid] = f
        for eid in f['entity_ids']:
            trial['entities'][eid] = meta['entities'][eid]
        trial['conditions'][f['condition_ref']] = meta['conditions'][f['condition_ref']]
        trial['comparisons'][f['comparison_ref']] = meta['comparisons'][f['comparison_ref']]
        sync(trial)
        if len(compact(trial)) <= budget:
            packet = trial
        else:
            metadata_dropped.append(fid)
    for block in blocks:
        attempt(block, budget)
    sync(packet)
    chars = len(compact(packet))
    assert chars <= budget and packet['sentences']
    return (packet, {'character_budget': budget, 'initial_sentence_budget': sentence_budget, 'characters': chars, 'candidate_sentences': len(candidate), 'final_sentences': len(packet['sentences']), 'findings_in_context': len(packet['findings']), 'candidate_blocks': len(blocks), 'accepted_seeds': len(set(picked)), 'budget_rejected_blocks': len(dropped), 'dropped_blocks': dropped, 'metadata_dropped': metadata_dropped, 'window_radius': WINDOW, 'max_papers': 10, 'max_source_findings': 50})

def retrieve(store, paper_index, sentence_index, text, budget=CHAR_BUDGET):
    """Retrieve evidence with the same search, context and budget rules as v3."""
    base = search(paper_index, text)
    finding_ids = base.pop("finding_node_ids")
    base["findings"] = store.expanded_findings(finding_ids)
    meta = metadata(store, text, base)
    pool, blocks = candidates(store, sentence_index, text, base)
    context, stats = pack(meta, pool, blocks, budget)
    return {"query_text": text, "ranked_papers": base["ranked_papers"],
            "candidate_sentences": pool, "context": context, "packing": stats,
            "retrieval_inputs": ["claim text"], "gold_used_in_retrieval": False}
