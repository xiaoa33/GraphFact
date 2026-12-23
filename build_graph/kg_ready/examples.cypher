// ApoE4论文的发现与原文证据
MATCH (f:Finding {doc_id:4709641})-[ev:EVIDENCED_BY]->(s:Sentence)
RETURN f.local_finding_id, f.statement, f.direction, f.polarity,
       s.sentence_id, s.text, ev.roles_json LIMIT 30;

// 联合因素，保留组逻辑和成员操作
MATCH (f:Finding {doc_id:4303075})-[:HAS_SUBJECT]->(g:ParticipantGroup)
MATCH (g)-[m:HAS_MEMBER]->(r:SourceEntity)-[:RESOLVES_TO]->(e:Entity)
RETURN f.local_finding_id, g.text, g.combination,
       collect({entity:e.name, operation:m.operation, aspect:m.aspect}) AS members;

// 待定实体候选，不是SAME_AS
MATCH (c:AlignmentCandidate {token:'p53'})-[:HAS_CANDIDATE]->(e:Entity)
RETURN c.status, e.name, e.entity_type, e.taxon, e.scope_json LIMIT 30;
