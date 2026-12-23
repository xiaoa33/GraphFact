"""Boundary checks for SciFact and the team's version 1 finding export."""
import hashlib
import json
import ssl
import tarfile
import urllib.request
from pathlib import Path

URL = "https://scifact.s3-us-west-2.amazonaws.com/release/latest/data.tar.gz"
SHA256 = "b8d6c89624cb2ed74dee8938effc4f5d8bd2086887880af8110d64be4ceade62"
RELATIONS = {"increase", "decrease", "no_effect", "associate", "cause", "other"}


def tls_context():
    context = ssl.create_default_context()
    # Some python.org macOS installations have no bundled CA store.
    if not context.get_ca_certs() and Path("/etc/ssl/cert.pem").is_file():
        context.load_verify_locations("/etc/ssl/cert.pem")
    return context


def download(path):
    path = Path(path)
    if path.exists():
        if hashlib.sha256(path.read_bytes()).hexdigest() == SHA256:
            return
        raise ValueError("目标已有不同文件，请指定其他路径")
    path.parent.mkdir(parents=True, exist_ok=True)
    with urllib.request.urlopen(URL, timeout=60, context=tls_context()) as response, tarfile.open(
        fileobj=response, mode="r|gz"
    ) as archive:
        for item in archive:
            if item.name == "data/corpus.jsonl" and item.isfile():
                data = archive.extractfile(item).read(32_000_000)
                if hashlib.sha256(data).hexdigest() != SHA256:
                    raise ValueError("SciFact 语料校验失败，请检查上游版本")
                with path.open("xb") as f:
                    f.write(data)
                return
    raise ValueError("压缩包中没有语料")


def rows(path):
    with open(path, encoding="utf-8-sig") as file:
        for line_no, line in enumerate(file, 1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
                if not isinstance(row, dict):
                    raise ValueError("需要 JSON 对象")
                yield row
            except ValueError as e:
                raise ValueError(f"{path}:{line_no} {e}") from e


def string(x):
    return isinstance(x, str) and bool(x.strip())


def load(corpus, findings=None):
    docs = {}
    for row in rows(corpus):
        key = row.get("doc_id")
        sentences = row.get("abstract")
        if (type(key) is not int or key in docs or not string(row.get("title"))
                or not isinstance(sentences, list) or not sentences or not all(map(string, sentences))):
            raise ValueError(f"文献格式错误或 ID 重复 {key}")
        docs[key] = {k: row[k] for k in ("doc_id", "title", "abstract")}
    if not docs:
        raise ValueError("语料为空")
    graph = {}
    for row in rows(findings) if findings else ():
        key = row.get("id")
        doc, sid = row.get("doc_id"), row.get("sent_id")
        if not string(key) or key in graph:
            raise ValueError(f"发现 ID 为空或重复 {key}")
        if (type(doc) is not int or doc not in docs or type(sid) is not int
                or not 0 <= sid < len(docs[doc]["abstract"])):
            raise ValueError(f"{key} 引用未知文献或句号越界 {doc}/{sid}")
        if row.get("text", docs[doc]["abstract"][sid]) != docs[doc]["abstract"][sid]:
            raise ValueError(f"{key} 引文与原句不一致")
        if (not all(string(row.get(k)) for k in ("subject", "object", "relation"))
                or row["relation"] not in RELATIONS):
            raise ValueError(f"{key} 主体、客体或关系无效")
        clean = {k: row[k] for k in ("id", "doc_id", "sent_id", "subject", "object", "relation")}
        for k in ("subject_aliases", "object_aliases", "conditions", "numbers"):
            values = row.get(k, [])
            if not isinstance(values, list) or not all(map(string, values)):
                raise ValueError(f"{key} {k} 应为字符串数组")
            clean[k] = values
        graph[key] = clean
    return docs, list(graph.values())
