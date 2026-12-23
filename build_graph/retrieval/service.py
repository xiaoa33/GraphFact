"""Public retrieval API, shared indices and backend lifetime management."""
from __future__ import annotations

import datetime
import json
import os
import re
from pathlib import Path

from . import engine
from .citations import validate_answer, SYSTEM
from .store import SQLiteStore, Neo4jStore, prepare_access, readonly

DEFAULT_ROOT = Path(__file__).resolve().parents[2]


def paths(project_root=None):
    root = Path(project_root).resolve() if project_root else DEFAULT_ROOT
    base = root / "build_graph"
    return {"root": root, "base": base, "graph": base / "kg_ready/bundle/graph.sqlite",
            "paper_index": base / "retrieval_v2/search.sqlite", "sentence_index": base / "retrieval_v3/sentence_index.sqlite",
            "access": base / "retrieval/graph_access.sqlite", "overlay": base / "retrieval_v2/transition_edges.json",
            "manifest": base / "kg_ready/bundle/manifest.json"}


def progress(event, **fields):
    logfile = paths()["base"] / "retrieval/progress.log"
    logfile.parent.mkdir(parents=True, exist_ok=True)
    now = datetime.datetime.now().astimezone().isoformat(timespec="seconds")
    done, total = fields.get("completed", 0), fields.get("total", 0)
    label = f" {done}/{total} {done / total:.1%}" if total else ""
    with logfile.open("a", encoding="utf-8") as f:
        f.write(now + " " + event + label + " " + json.dumps(fields, ensure_ascii=False) + "\n")


def prepare(project_root=None, progress_callback=progress):
    """Build only the portable adjacency cache; existing graph/FTS data are read-only."""
    p = paths(project_root)
    for key in ("graph", "paper_index", "sentence_index", "overlay", "manifest"):
        if not p[key].is_file():
            raise FileNotFoundError(f"Required artifact missing: {p[key]}")
    prepare_access(p["graph"], p["access"], progress_callback)
    return p


class EvidenceRetriever:
    """Reusable reader. Use a context manager for repeated claims.

    SQLite is portable and needs no password or external Python dependency.
    Neo4j uses a supplied session, or explicit credentials/environment variables.
    Neither backend calls a language model or consumes standard claim labels.
    """

    def __init__(self, *, project_root=None, backend="sqlite", session=None,
                 uri=None, user=None, password=None, database=None):
        p = paths(project_root)
        self.backend = backend
        self.driver = self.session = None
        try:
            if backend == "sqlite":
                prepare(project_root)
                manifest = json.loads(p["manifest"].read_text(encoding="utf-8"))
                self.store = SQLiteStore(p["graph"], p["access"], p["overlay"], manifest["namespace"])
            elif backend == "neo4j":
                if session is None:
                    try:
                        from neo4j import GraphDatabase
                    except ImportError:
                        raise RuntimeError("Neo4j方式需先安装neo4j驱动；SQLite方式不需要额外依赖") from None
                    secret = password or os.environ.get("NEO4J_PASSWORD")
                    if not secret:
                        raise ValueError("Neo4j backend requires NEO4J_PASSWORD or an explicit password")
                    self.driver = GraphDatabase.driver(uri or os.environ.get("NEO4J_URI", "bolt://127.0.0.1:7687"), auth=(user or os.environ.get("NEO4J_USER", "neo4j"), secret))
                    self.driver.verify_connectivity()
                    self.session = self.driver.session(database=database or os.environ.get("NEO4J_DATABASE", "neo4j"))
                    session = self.session
                namespace = json.loads(p["manifest"].read_text(encoding="utf-8"))["namespace"]
                self.store = Neo4jStore(session, namespace)
            else:
                raise ValueError("backend must be sqlite or neo4j")
            self.paper_index = readonly(p["paper_index"])
            self.sentence_index = readonly(p["sentence_index"])
        except BaseException:
            self.close()
            raise

    def retrieve(self, claim, *, budget_chars=engine.CHAR_BUDGET):
        if not isinstance(claim, str) or not claim.strip():
            raise ValueError("claim must be nonempty English text")
        if not engine.norm(claim):
            raise ValueError("Use an English claim or scientific identifier supported by the corpus")
        if type(budget_chars) is not int or budget_chars <= 0:
            raise ValueError("budget_chars must be a positive integer")
        try:
            result = engine.retrieve(self.store, self.paper_index, self.sentence_index, claim, budget_chars)
            result.update(status="OK", method_version="v3-final", backend=self.backend)
            return result
        except RuntimeError as exc:
            if str(exc) != "No local search candidates":
                raise
            return {"status": "NO_CANDIDATES", "query_text": claim, "ranked_papers": [],
                    "candidate_sentences": {}, "context": {"claim": claim, "papers": [],
                    "sentences": {}, "findings": {}, "entities": {}, "conditions": {},
                    "comparisons": {}, "retrieval_note": "No lexical graph candidates were found."},
                    "packing": {"characters": 0, "character_budget": budget_chars,
                    "candidate_sentences": 0, "final_sentences": 0},
                    "retrieval_inputs": ["claim text"], "gold_used_in_retrieval": False}

    def get_finding(self, doc_id, finding_id):
        """Read full original fields, including analysis, measurements and qualifiers."""
        if type(doc_id) is not int or not isinstance(finding_id, str) or not re.fullmatch(r"f\d+", finding_id):
            raise ValueError("Use an integer doc_id and a local finding_id such as f5")
        raw = self.store.raw_finding(doc_id, finding_id)
        return {"doc_id": doc_id, "finding_id": finding_id, "finding": raw,
                "local_entity_names": {r["local"]: r["name"] for r in self.store.source_entities([doc_id])}}

    def close(self):
        for name in ("paper_index", "sentence_index", "store", "session", "driver"):
            obj = getattr(self, name, None)
            if obj is not None:
                obj.close()
                setattr(self, name, None)

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()


def retrieve_evidence(claim, *, budget_chars=engine.CHAR_BUDGET, **options):
    """One-shot convenience API. Result['context'] is the model-ready context."""
    with EvidenceRetriever(**options) as reader:
        return reader.retrieve(claim, budget_chars=budget_chars)
