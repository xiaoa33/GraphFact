import hashlib
from pathlib import Path

from . import llm
from .io import load
from .retrieval import Index
from .reasoning import parse, decide


class Verifier:
    def __init__(self, corpus, findings=None, *, model=None, top_k=6, semantic=False, llm_parse=False):
        if type(top_k) is not int or not 1 <= top_k <= 30:
            raise ValueError("top_k 范围为 1 至 30")
        self.docs, graph = load(corpus, findings)
        self.model, self.top_k = model, top_k
        if llm_parse and not model:
            raise ValueError("--llm-parse 需要 --model")
        self.llm_parse = llm_parse
        self.version = {"corpus_sha256": hashlib.sha256(Path(corpus).read_bytes()).hexdigest(),
                        "findings_sha256": hashlib.sha256(Path(findings).read_bytes()).hexdigest()
                        if findings else None, "top_k": top_k}
        self.version.update(version="2.0", semantic=semantic, llm_parse=llm_parse)
        self.semantic = None
        if semantic:
            from .models import ensure_models
            ensure_models()
            try:
                from .semantic import Semantic
            except ImportError as exc:
                raise ValueError("请在虚拟环境安装 requirements.txt") from exc
            self.semantic = Semantic(self.docs, graph, self.version["corpus_sha256"])
        demo = Path(__file__).resolve().parent.parent / "examples" / "findings.jsonl"
        self.stats = {"documents": len(self.docs), "findings": len(graph),
                      "sample_graph": bool(findings and Path(findings).resolve() == demo),
                      "sentences": sum(len(d["abstract"]) for d in self.docs.values()),
                      "model": model, **self.version}
        self.index = Index(self.docs, graph)

    def verify(self, claim, claim_id=None):
        if not isinstance(claim, str) or not 1 <= len(claim.strip()) <= 1500:
            raise ValueError("请输入 1 至 1500 个字符的命题")
        if claim_id is not None and type(claim_id) not in (str, int):
            raise ValueError("命题 ID 应为整数或字符串")
        claim = claim.strip()
        parsed = parse(claim)
        local = parsed
        warnings = []
        query = claim
        if self.llm_parse:
            try:
                parsed = llm.parse_claim(claim, self.model)
                query += " " + parsed["subject"] + " " + parsed["object"]
            except (OSError, ValueError, TypeError, KeyError, IndexError, AttributeError) as exc:
                warnings.append(f"模型解析失败，使用本地解析（{type(exc).__name__}）")
        candidates = self.index.search(query, self.top_k * (4 if self.semantic else 1))
        if self.semantic:
            candidates = self.semantic.search(claim, candidates, self.top_k)
        for c in candidates:
            d, i = c["doc_id"], c["sent_id"]
            abstract = self.docs[d]["abstract"]
            c["context"] = [dict(doc_id=d, sent_id=j, text=abstract[j])
                            for j in (i-1, i+1) if 0 <= j < len(abstract)]
        rule = decide(claim, local, candidates)
        verdict, method, details = rule, "rules", None
        if self.semantic and candidates:
            from .semantic import select
            scores = self.semantic.infer(claim, candidates)
            details = {"scores": scores}
            decision = select(claim, candidates, scores, rule)
            if decision:
                verdict, method = decision, "semantic"
        if self.model and candidates:
            try:
                verdict = llm.review(claim, candidates, self.model)
                method = "llm"
            except (OSError, ValueError, TypeError, KeyError, IndexError, AttributeError) as exc:
                warnings.append(f"模型调用或引用校验失败，已回退至本地判定（{type(exc).__name__}）")
        evidence = [{"doc_id": candidates[i]["doc_id"], "sent_id": candidates[i]["sent_id"],
                     "text": candidates[i]["text"]} for i in verdict["citations"]]
        return {"id": claim_id, "claim": claim, "parsed": parsed, **verdict,
                "evidence": evidence, "candidates": candidates, "method": method,
                "warning": "；".join(warnings) or None, "rules": rule, "model": self.model,
                "semantic": details, "config": self.version}
