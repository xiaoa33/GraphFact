"""Export validated SciFact findings from an existing Neo4j database."""

import argparse
import json
import logging
import os
import sys
import tempfile
from contextlib import closing
from pathlib import Path
from urllib.parse import urlsplit

from . import io


DEFAULT_QUERY = """\
MATCH (f:Finding)-[:SUPPORTED_BY]->(s:Sentence)<-[:HAS_SENTENCE]-(d:Document)
RETURN f.id AS id, d.doc_id AS doc_id, s.sent_id AS sent_id,
       f.subject AS subject, f.relation AS relation, f.object AS object,
       f.subject_aliases AS subject_aliases, f.object_aliases AS object_aliases,
       f.conditions AS conditions, f.numbers AS numbers, s.text AS text
ORDER BY doc_id, sent_id, id
"""
REQUIRED = ("id", "doc_id", "sent_id", "subject", "relation", "object")
OPTIONAL = ("subject_aliases", "object_aliases", "conditions", "numbers", "text")
BOLT_SCHEMES = {"bolt", "bolt+s", "bolt+ssc", "neo4j", "neo4j+s", "neo4j+ssc"}


class ExportError(Exception):
    """An export failure safe to display on the command line."""


def _connection():
    names = ("NEO4J_URI", "NEO4J_USER", "NEO4J_PASSWORD")
    missing = [name for name in names if not os.environ.get(name)]
    if missing:
        raise ExportError("请设置环境变量 " + "、".join(missing))
    uri, user, password = (os.environ[name] for name in names)
    try:
        parsed = urlsplit(uri)
        valid_uri = (parsed.scheme in BOLT_SCHEMES and parsed.hostname
                     and parsed.username is None)
    except ValueError:
        valid_uri = False
    if not valid_uri:
        raise ExportError("NEO4J_URI 须使用 Bolt 连接地址，用户名和密码请使用专用环境变量")
    database = os.environ.get("NEO4J_DATABASE") or None
    return uri, (user, password), database


def _require_read(summary):
    if (summary.query_type != "r" or summary.counters.contains_updates
            or summary.counters.contains_system_updates):
        raise ExportError("Neo4j 未确认查询为只读，已中止导出")


def _write_findings(query, output):
    try:
        from neo4j import GraphDatabase, READ_ACCESS
        from neo4j.exceptions import DriverError, Neo4jError
    except ImportError:
        raise ExportError("请先安装 Neo4j 官方 Python 驱动，见 docs/Neo4j.md") from None

    uri, auth, database = _connection()
    try:
        with GraphDatabase.driver(uri, auth=auth, warn_notification_severity="OFF") as driver:
            with driver.session(database=database, default_access_mode=READ_ACCESS) as session:
                with closing(session.begin_transaction()) as tx:
                    _require_read(tx.run("EXPLAIN\n" + query).consume())
                    result = tx.run(query)
                    columns = set(result.keys())
                    missing = [field for field in REQUIRED if field not in columns]
                    if missing:
                        raise ExportError("查询缺少必填列 " + "、".join(missing))
                    optionals = [field for field in OPTIONAL if field in columns]
                    for number, record in enumerate(result, 1):
                        row = {field: record[field] for field in REQUIRED}
                        for field in optionals:
                            if record[field] is not None:
                                row[field] = record[field]
                        try:
                            output.write(json.dumps(row, ensure_ascii=False, allow_nan=False) + "\n")
                        except (TypeError, ValueError):
                            raise ExportError(f"查询结果第 {number} 行无法写为 UTF-8 JSON") from None
                    _require_read(result.consume())
    except (DriverError, Neo4jError, ValueError):
        raise ExportError("Neo4j 连接或查询失败，请检查驱动版本、连接配置、读取权限及 Cypher") from None


def export(corpus, destination, query=DEFAULT_QUERY):
    destination = Path(destination)
    if os.path.lexists(destination):
        raise ExportError("输出路径已存在，请指定新路径")
    if not Path(corpus).is_file():
        raise ExportError("找不到语料文件，请检查 --corpus")
    try:
        with tempfile.TemporaryDirectory(dir=destination.parent) as temp:
            staged = Path(temp) / "findings.jsonl"
            with staged.open("w", encoding="utf-8", newline="\n") as output:
                _write_findings(query, output)
            try:
                _, findings = io.load(corpus, staged)
            except (OSError, ValueError):
                raise ExportError("语料或导出数据未通过接口校验，请检查字段、ID、句号及原句") from None
            # A same-directory hard link publishes atomically and never replaces a file.
            destination.hardlink_to(staged)
    except FileExistsError:
        raise ExportError("输出路径已存在，请指定新路径") from None
    except OSError:
        raise ExportError("写入失败，请检查输出目录、权限及文件系统的硬链接支持") from None
    return len(findings)


def main(argv=None):
    parser = argparse.ArgumentParser(description="从 Neo4j 只读导出 SciFact 研究发现")
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--output", type=Path, help="新建 findings.jsonl 的路径")
    action.add_argument("--print-query", action="store_true", help="打印默认 Cypher 模板")
    parser.add_argument("--corpus", type=Path, default=Path("data/corpus.jsonl"),
                        help="对应的 SciFact corpus.jsonl")
    parser.add_argument("--query-file", type=Path, help="自定义 UTF-8 只读 Cypher 文件")
    args = parser.parse_args(argv)
    if args.print_query:
        if args.query_file is not None:
            parser.error("--print-query 只打印默认模板")
        print(DEFAULT_QUERY, end="")
        return 0

    query = DEFAULT_QUERY
    if args.query_file is not None:
        try:
            query = args.query_file.read_text(encoding="utf-8-sig").strip()
        except (OSError, ValueError):
            print("无法读取 UTF-8 查询文件", file=sys.stderr)
            return 1
        if not query:
            print("查询文件为空", file=sys.stderr)
            return 1
    try:
        count = export(args.corpus, args.output, query)
    except ExportError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    print(f"已导出并校验 {count} 条研究发现")
    return 0


if __name__ == "__main__":
    # Keep driver diagnostics (which may include configuration or Cypher) off the CLI.
    driver_log = logging.getLogger("neo4j")
    driver_log.addHandler(logging.NullHandler())
    driver_log.propagate = False
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(130)
