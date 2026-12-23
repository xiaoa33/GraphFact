"""Read the same graph through portable SQLite or a caller-owned Neo4j session."""
from __future__ import annotations

import functools
import hashlib
import json
import sqlite3
import time
from pathlib import Path

EDGE_TYPES = {"HAS_SENTENCE": 1, "HAS_SOURCE_ENTITY": 2, "HAS_FINDING": 3,
              "RESOLVES_TO": 4, "REFERENCES": 5, "EVIDENCED_BY": 6}


def readonly(path):
    return sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)


def prepare_access(graph_path, access_path, progress=lambda *a, **k: None):
    """Build a small row-ID adjacency index without changing the graph snapshot."""
    stat = graph_path.stat()
    fingerprint = {"graph_bytes": stat.st_size, "graph_mtime_ns": stat.st_mtime_ns,
                   "schema_version": 1}
    if access_path.exists():
        with readonly(access_path) as db:
            old = json.loads(db.execute("SELECT value FROM metadata WHERE key='source'").fetchone()[0])
        if old == fingerprint:
            return
        raise RuntimeError("Graph snapshot changed; rebuild the derived adjacency index with --prepare --rebuild-access")
    access_path.parent.mkdir(parents=True, exist_ok=True)
    temporary = access_path.with_suffix(".building")
    if temporary.exists():
        raise RuntimeError(f"Unpublished adjacency index exists: {temporary}; inspect its progress log")
    progress("STARTED", phase="build portable graph adjacency", completed=0, total=922891)
    source = readonly(graph_path)
    rows = dict(source.execute("SELECT id,rowid FROM nodes"))
    target = sqlite3.connect(temporary)
    target.executescript("CREATE TABLE edges(edge_rowid INTEGER PRIMARY KEY,source INTEGER,target INTEGER,kind INTEGER); CREATE TABLE metadata(key TEXT PRIMARY KEY,value TEXT);")
    count = 0
    for done, (rowid, a, b, kind) in enumerate(source.execute("SELECT rowid,source,target,type FROM edges"), 1):
        if kind in EDGE_TYPES:
            target.execute("INSERT INTO edges VALUES(?,?,?,?)", (rowid, rows[a], rows[b], EDGE_TYPES[kind]))
            count += 1
        if done % 50000 == 0:
            target.commit()
            progress("PROGRESS", phase="build portable graph adjacency", completed=done, total=922891)
    target.executescript("CREATE INDEX outgoing ON edges(source,kind); CREATE INDEX incoming ON edges(target,kind);")
    target.execute("INSERT INTO metadata VALUES('source',?)", (json.dumps(fingerprint),))
    target.execute("INSERT INTO metadata VALUES('edge_count',?)", (str(count),))
    target.commit()
    if target.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
        raise RuntimeError("Adjacency index integrity check failed")
    target.close()
    source.close()
    temporary.replace(access_path)
    progress("FINISHED", phase="build portable graph adjacency", completed=done, total=done, indexed_edges=count)


def finding_record(p, evidence):
    raw = json.loads(p["raw_json"])
    return {"id": p["id"], "doc_id": p["doc_id"], "finding_id": p["local_finding_id"],
            "statement": p["statement"], "direction": p["direction"], "polarity": p["polarity"],
            "relation_category": p["relation_category"], "origin": p.get("origin"),
            "evidence_basis": p.get("evidence_basis"),
            "structured_context": {key: raw.get(key) for key in ("subject", "object", "comparison", "conditions", "qualifiers")},
            "evidence": evidence, "entities": [], "transitions": []}


def add_entity(finding, source, entity, role):
    item = {"entity_id": entity["entity_id"], "name": entity["name"],
            "type": entity["entity_type"], "taxon": entity.get("taxon")}
    if item not in finding["entities"]:
        finding["entities"].append(item)
    if role.startswith("TRANSITION_"):
        finding["transitions"].append({"role": role, "entity_id": entity["entity_id"], "source_name": source["name"]})


class SQLiteStore:
    """Read-only original graph plus the audited two-edge conversion overlay."""

    def __init__(self, graph_path, access_path, overlay_path, namespace):
        self.graph = readonly(graph_path)
        self.access = readonly(access_path)
        self.namespace = namespace
        self.overlay = {}
        for edge in json.loads(overlay_path.read_text(encoding="utf-8")):
            if edge["type"] not in ("TRANSITION_FROM", "TRANSITION_TO"):
                raise ValueError("Unknown graph overlay edge type")
            self.overlay.setdefault(edge["source"], []).append(edge)

    @functools.lru_cache(maxsize=20000)
    def _rid(self, node_id):
        row = self.graph.execute("SELECT rowid FROM nodes WHERE id=?", (node_id,)).fetchone()
        if row is None:
            raise ValueError(f"Unknown graph node: {node_id}")
        return row[0]

    @functools.lru_cache(maxsize=20000)
    def _node(self, rowid):
        row = self.graph.execute("SELECT id,props_json FROM nodes WHERE rowid=?", (rowid,)).fetchone()
        p = json.loads(row[1])
        p["id"] = row[0]
        return p

    def _out(self, rowid, kind):
        return self.access.execute("SELECT target,edge_rowid FROM edges WHERE source=? AND kind=? ORDER BY edge_rowid", (rowid, EDGE_TYPES[kind])).fetchall()

    def source_entities(self, docs):
        for doc in docs:
            parent = self._rid(f"{self.namespace}:P:{doc}")
            for rowid, _ in self._out(parent, "HAS_SOURCE_ENTITY"):
                p = self._node(rowid)
                yield {"doc": p["doc_id"], "local": p["local_entity_id"], "name": p["name"]}

    def paper_sentences(self, docs):
        for doc in docs:
            parent = self._rid(f"{self.namespace}:P:{doc}")
            for rowid, _ in self._out(parent, "HAS_SENTENCE"):
                p = self._node(rowid)
                yield {"paper": doc, "node_id": p["id"], "sid": p["sentence_id"], "text": p["text"]}

    def expanded_findings(self, finding_ids):
        result = []
        for node_id in finding_ids:
            rowid = self._rid(node_id)
            p = self._node(rowid)
            evidence = []
            for target, edge_rowid in self._out(rowid, "EVIDENCED_BY"):
                s = self._node(target)
                edge = json.loads(self.graph.execute("SELECT props_json FROM edges WHERE rowid=?", (edge_rowid,)).fetchone()[0])
                evidence.append({"doc_id": s["doc_id"], "sentence_id": s["sentence_id"], "text": s["text"], "roles": json.loads(edge["roles_json"])})
            f = finding_record(p, evidence)
            sources = [(target, "REFERENCES") for target, _ in self._out(rowid, "REFERENCES")]
            sources += [(self._rid(edge["target"]), edge["type"]) for edge in self.overlay.get(node_id, [])]
            for source_rowid, role in sources:
                source = self._node(source_rowid)
                resolved = self._out(source_rowid, "RESOLVES_TO")
                if len(resolved) != 1:
                    raise ValueError("SourceEntity must resolve to exactly one Entity")
                add_entity(f, source, self._node(resolved[0][0]), role)
            result.append(f)
        return result

    def raw_finding(self, doc_id, finding_id):
        node_id = f"{self.namespace}:F:{doc_id}:{finding_id}"
        return json.loads(self._node(self._rid(node_id))["raw_json"])

    def close(self):
        self.graph.close()
        self.access.close()
        self._node.cache_clear()
        self._rid.cache_clear()


class Neo4jStore:
    """Use an existing session; caller owns its connection and credentials."""

    def __init__(self, session, namespace):
        self.session = session
        self.namespace = namespace

    def source_entities(self, docs):
        return list(self.session.run("MATCH (p:Paper)-[:HAS_SOURCE_ENTITY]->(s:SourceEntity) WHERE p.doc_id IN $docs AND p.dataset=$dataset RETURN s.doc_id AS doc,s.local_entity_id AS local,s.name AS name", docs=docs, dataset=self.namespace))

    def paper_sentences(self, docs):
        return list(self.session.run("MATCH (p:Paper)-[:HAS_SENTENCE]->(s:Sentence) WHERE p.doc_id IN $docs AND p.dataset=$dataset RETURN p.doc_id AS paper,s.id AS node_id,s.sentence_id AS sid,s.text AS text", docs=docs, dataset=self.namespace))

    def expanded_findings(self, finding_ids):
        records = {}
        query = "MATCH (f:Finding) WHERE f.id IN $ids OPTIONAL MATCH (f)-[r:EVIDENCED_BY]->(s:Sentence) RETURN properties(f) AS f,collect({s:properties(s),roles:r.roles_json}) AS evidence"
        for row in self.session.run(query, ids=finding_ids):
            p = row["f"]
            ev = [{"doc_id": e["s"]["doc_id"], "sentence_id": e["s"]["sentence_id"], "text": e["s"]["text"], "roles": json.loads(e["roles"])} for e in row["evidence"] if e["s"]]
            records[p["id"]] = finding_record(p, ev)
        query = "MATCH (f:Finding) WHERE f.id IN $ids MATCH (f)-[r:REFERENCES|TRANSITION_FROM|TRANSITION_TO]->(s:SourceEntity)-[:RESOLVES_TO]->(e:Entity) RETURN f.id AS fid,type(r) AS role,properties(s) AS source,properties(e) AS entity"
        for row in self.session.run(query, ids=finding_ids):
            add_entity(records[row["fid"]], row["source"], row["entity"], row["role"])
        return [records[fid] for fid in finding_ids]

    def raw_finding(self, doc_id, finding_id):
        node_id = f"{self.namespace}:F:{doc_id}:{finding_id}"
        row = self.session.run("MATCH (f:Finding {id:$id}) RETURN f.raw_json AS raw", id=node_id).single()
        if row is None:
            raise ValueError(f"Unknown Finding: {doc_id}/{finding_id}")
        return json.loads(row["raw"])

    def close(self):
        pass
