import argparse
import hashlib
import importlib.util
import json
import os
import sys
import tempfile
from pathlib import Path

from .io import download, rows, load


def batch(engine, src, dest, resume=False):
    if dest.exists():
        raise ValueError(f"请指定一个新的输出路径，已存在 {dest}")
    dest.parent.mkdir(parents=True, exist_ok=True)
    seen = set()
    cache = dest.with_name(dest.name + ".parts")
    if resume:
        cache.mkdir(exist_ok=True)
        config = [engine.version, engine.model, os.getenv("KG_BASE_URL")]
        source = sorted(Path(__file__).parent.glob("*.py"))
        signature = hashlib.sha256(json.dumps(config, sort_keys=True).encode())
        for module in source:
            signature.update(module.read_bytes())
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        path = Path(tmp) / "result"
        with path.open("w", encoding="utf-8") as out:
            for row in rows(src):
                cid = row.get("id")
                if type(cid) not in (int, str) or cid in seen:
                    raise ValueError(f"缺少命题 ID 或 ID 重复 {cid}")
                seen.add(cid)
                claim = row.get("claim")
                if resume:
                    key = signature.copy()
                    key.update(json.dumps([cid, claim]).encode())
                    part = cache / (key.hexdigest() + ".json")
                    if part.exists():
                        result = json.loads(part.read_text(encoding="utf-8"))
                        if (result["id"] != cid or result["claim"] != claim.strip()
                                or result["config"] != engine.version):
                            raise ValueError("断点与当前命题不匹配")
                        print(json.dumps(result, ensure_ascii=False, allow_nan=False), file=out)
                        continue
                result = engine.verify(claim, cid)
                if resume and not result["warning"]:
                    checkpoint = Path(tmp) / "checkpoint"
                    checkpoint.write_text(json.dumps(result, allow_nan=False), encoding="utf-8")
                    checkpoint.replace(part)
                print(json.dumps(result, ensure_ascii=False, allow_nan=False), file=out)
        if not seen:
            raise ValueError("命题文件为空")
        dest.hardlink_to(path)


def batch_context(engine, src, dest):
    """Verify a directory of GraphFact context JSON files (or a single context JSON) into JSONL."""
    if dest.exists():
        raise ValueError(f"请指定一个新的输出路径，已存在 {dest}")
    src_path = Path(src)
    if src_path.is_file():
        files = [src_path]
    elif src_path.is_dir():
        files = sorted(p for p in src_path.glob("*.json") if p.is_file())
    else:
        raise ValueError(f"未找到 GraphFact 上下文路径：{src_path}")
    if not files:
        raise ValueError(f"目录中没有可核验的上下文 JSON：{src_path}")
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        path = Path(tmp) / "result"
        with path.open("w", encoding="utf-8") as out:
            for item in files:
                raw = json.loads(item.read_text(encoding="utf-8"))
                context = raw["context"] if isinstance(raw, dict) and "context" in raw and "sentences" not in raw else raw
                cid = int(item.stem) if item.stem.isdigit() else item.stem
                result = engine.verify_context(
                    context,
                    claim_id=cid,
                    retrieval_meta=raw if isinstance(raw, dict) and "context" in raw and "sentences" not in raw else None,
                )
                print(json.dumps(result, ensure_ascii=False, allow_nan=False), file=out)
        dest.hardlink_to(path)


def _auto_semantic(requested):
    if requested is not None:
        return requested
    from .models import ROOT, MODELS
    enabled = (all(importlib.util.find_spec(m) for m in ("numpy", "onnxruntime", "tokenizers"))
               and all((ROOT / k / "model_qint8_arm64.onnx").is_file() for k in MODELS))
    if not enabled:
        print("本地语义模型未启用，当前使用基础规则。详见 README.md。", file=sys.stderr)
    return enabled


def main():
    parser = argparse.ArgumentParser(description="SciFact 图文事实核验（支持对接成员A GraphFact）")
    commands = parser.add_subparsers(dest="command", required=True)
    for action in ("download", "check", "verify", "batch", "serve", "verify-context", "batch-context"):
        cmd = commands.add_parser(action)
        if action in ("download", "check", "verify", "batch", "serve"):
            cmd.add_argument("--corpus", default="data/corpus.jsonl")
        if action == "download":
            continue
        if action in ("check", "verify", "batch", "serve"):
            cmd.add_argument("--findings", help="图谱导出的 JSONL，省略时只使用文本")
        if action == "check":
            continue
        if action in ("verify", "batch", "serve"):
            cmd.add_argument("--graphfact", type=Path,
                             help="成员A GraphFact 仓库目录（包含 retrieve_evidence.py）")
            cmd.add_argument("--backend", choices=("sqlite", "neo4j"), default="sqlite",
                             help="GraphFact 图谱后端（默认 sqlite）")
            cmd.add_argument("--budget-chars", type=int, default=48000,
                             help="GraphFact 上下文字符预算（默认 48000）")
        cmd.add_argument("--model", help="启用 OpenAI 兼容模型复核")
        mode = cmd.add_mutually_exclusive_group()
        mode.add_argument("--semantic", dest="semantic", action="store_true", default=None,
                          help="开启本地向量检索与自然语言推断")
        mode.add_argument("--rules", dest="semantic", action="store_false", help="禁用本地语义模型")
        cmd.add_argument("--llm-parse", action="store_true", help="额外使用模型解析命题并扩展检索")
        cmd.add_argument("--top-k", type=int, default=6)
        if action == "verify":
            cmd.add_argument("claim")
            cmd.add_argument("--answer-only", action="store_true",
                             help="仅输出符合 GraphFact answer.schema.json 的答案对象（需配合 --graphfact）")
        if action == "verify-context":
            cmd.add_argument("context_file", type=Path,
                             help="成员A retrieve_evidence.py 输出的 context 或完整结果 JSON")
            cmd.add_argument("--claim", help="可选，覆盖 context 中的命题文本")
            cmd.add_argument("--answer-only", action="store_true",
                             help="仅输出符合 GraphFact answer.schema.json 的答案对象")
        if action == "batch":
            cmd.add_argument("--resume", action="store_true", help="保存并复用成功的单条结果")
            cmd.add_argument("input", type=Path)
            cmd.add_argument("output", type=Path)
        if action == "batch-context":
            cmd.add_argument("input", type=Path, help="GraphFact 上下文 JSON 目录或单文件")
            cmd.add_argument("output", type=Path, help="输出 JSONL 路径")
        if action == "serve":
            cmd.add_argument("--port", type=int, default=8765)
            cmd.add_argument("--open", action="store_true", help="在默认浏览器打开演示")
    args = parser.parse_args()
    if args.command == "download":
        download(args.corpus)
        print("已核对语料 SHA-256", args.corpus)
        return
    if args.command == "check":
        corpus = args.corpus
        if corpus == "data/corpus.jsonl" and not Path(corpus).is_file() and Path("raw_data/data/corpus.jsonl").is_file():
            corpus = "raw_data/data/corpus.jsonl"
        docs, findings = load(corpus, args.findings)
        print(f"{len(docs)} 篇摘要，{len(findings)} 条研究发现")
        return

    args.semantic = _auto_semantic(args.semantic)
    if args.command in ("verify-context", "batch-context"):
        from .graphfact import GraphFactVerifier
        engine = GraphFactVerifier(
            model=args.model, top_k=args.top_k, semantic=args.semantic, llm_parse=args.llm_parse
        )
        try:
            if args.command == "verify-context":
                raw = json.loads(args.context_file.read_text(encoding="utf-8"))
                is_full = isinstance(raw, dict) and "context" in raw and "sentences" not in raw
                ctx = raw["context"] if is_full else raw
                res = engine.verify_context(ctx, claim=args.claim, retrieval_meta=raw if is_full else None)
                out = res["answer"] if args.answer_only else res
                print(json.dumps(out, indent=2, ensure_ascii=False))
            else:
                batch_context(engine, args.input, args.output)
        finally:
            engine.close()
        return

    graphfact_root = getattr(args, "graphfact", None)
    if graphfact_root is None and not getattr(args, "findings", None) and Path("retrieve_evidence.py").is_file():
        from .graphfact import _is_lfs_pointer
        gf_db = Path("build_graph/kg_ready/bundle/graph.sqlite")
        if gf_db.is_file() and not _is_lfs_pointer(gf_db):
            graphfact_root = Path(".")

    if graphfact_root:
        from .graphfact import GraphFactVerifier
        engine = GraphFactVerifier(
            graphfact_root, backend=args.backend, budget_chars=args.budget_chars,
            model=args.model, top_k=args.top_k, semantic=args.semantic, llm_parse=args.llm_parse,
        )
    else:
        if getattr(args, "answer_only", False):
            raise ValueError("--answer-only 仅适用于 --graphfact 或 verify-context 模式")
        corpus = args.corpus
        if corpus == "data/corpus.jsonl" and not Path(corpus).is_file() and Path("raw_data/data/corpus.jsonl").is_file():
            corpus = "raw_data/data/corpus.jsonl"
        from .engine import Verifier
        engine = Verifier(corpus, args.findings, model=args.model, top_k=args.top_k,
                          semantic=args.semantic, llm_parse=args.llm_parse)
    try:
        if args.command == "verify":
            res = engine.verify(args.claim)
            out = res["answer"] if getattr(args, "answer_only", False) else res
            print(json.dumps(out, indent=2, ensure_ascii=False))
        elif args.command == "batch":
            batch(engine, args.input, args.output, args.resume)
        else:
            from .server import make_server
            with make_server(engine, args.port) as server:
                url = f"http://127.0.0.1:{server.server_port}"
                print(url, flush=True)
                if args.open:
                    import webbrowser
                    webbrowser.open(url)
                server.serve_forever()
    finally:
        if hasattr(engine, "close"):
            engine.close()


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, RuntimeError) as exc:
        sys.exit(str(exc))
    except KeyboardInterrupt:
        sys.exit(130)
