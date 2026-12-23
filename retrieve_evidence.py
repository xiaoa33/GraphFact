"""成员A交付：最新证据检索入口，无需大模型API。

命令行：python retrieve_evidence.py --claim "ApoE4 ..." --output result.json
Python：from retrieve_evidence import EvidenceRetriever, retrieve_evidence, validate_answer
默认使用只读SQLite图；多条命题请复用EvidenceRetriever实例。
详见文档/交接说明.md。
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from build_graph.retrieval.service import EvidenceRetriever, prepare, retrieve_evidence
from build_graph.retrieval.citations import validate_answer, SYSTEM

__all__ = ["EvidenceRetriever", "retrieve_evidence", "validate_answer", "SYSTEM"]


def main():
    parser = argparse.ArgumentParser(description="从SciFact知识图谱检索研究发现、实体和可引用原句；不调用LLM")
    parser.add_argument("--claim", help="英文命题")
    parser.add_argument("--output", type=Path, help="保存JSON结果")
    parser.add_argument("--backend", choices=("sqlite", "neo4j"), default="sqlite")
    parser.add_argument("--context-only", action="store_true", help="仅输出可送入模型的context")
    parser.add_argument("--budget-chars", type=int, default=48000)
    parser.add_argument("--prepare", action="store_true", help="准备本地邻接索引，不检索、不调用API")
    parser.add_argument("--rebuild-access", action="store_true", help="与--prepare同时使用，仅重建可再生的邻接索引")
    args = parser.parse_args()
    if args.rebuild_access and not args.prepare:
        parser.error("--rebuild-access requires --prepare")
    if args.prepare:
        if args.rebuild_access:
            from build_graph.retrieval.service import paths
            cache = paths()["access"]
            if cache.is_file():
                cache.unlink()  # explicitly requested single derived index, never graph data
        p = prepare()
        print(json.dumps({"status": "READY", "access_index": str(p["access"]), "model_api_calls": 0}, ensure_ascii=False))
        return
    if not args.claim:
        parser.error("provide --claim, or use --prepare")
    try:
        result = retrieve_evidence(args.claim, backend=args.backend, budget_chars=args.budget_chars)
    except (ValueError, RuntimeError, FileNotFoundError) as exc:
        parser.exit(2, f"检索失败：{exc}\n")
    output = result["context"] if args.context_only else result
    text = json.dumps(output, ensure_ascii=False, indent=2) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(text, encoding="utf-8")
        print(f"已保存：{args.output}")
    else:
        if hasattr(sys.stdout, "reconfigure"):
            sys.stdout.reconfigure(encoding="utf-8")
        print(text, end="")


if __name__ == "__main__":
    main()
