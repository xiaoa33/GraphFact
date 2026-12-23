import io as streams
import json
import os
import sys
import tempfile
import unittest
from contextlib import ExitStack, redirect_stderr, redirect_stdout
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import MagicMock, patch

from kgverify import io, neo4j_export


def summary(query_type="r", *, updates=False, system_updates=False):
    return SimpleNamespace(
        query_type=query_type,
        counters=SimpleNamespace(contains_updates=updates, contains_system_updates=system_updates),
    )


class ExportTests(unittest.TestCase):
    def setUp(self):
        contexts = ExitStack()
        self.addCleanup(contexts.close)
        temp = contexts.enter_context(tempfile.TemporaryDirectory())
        self.directory = Path(temp)
        self.corpus = self.directory / "corpus.jsonl"
        self.output = self.directory / "findings.jsonl"
        self.sentence = "The treatment increased β-cell activity."
        self.corpus.write_text(json.dumps({
            "doc_id": 21, "title": "Treatment study", "abstract": [self.sentence],
        }) + "\n", encoding="utf-8")
        self.row = {
            "id": "study-1", "doc_id": 21, "sent_id": 0, "subject": "treatment",
            "relation": "increase", "object": "β-cell activity", "text": self.sentence,
            "conditions": None, "numbers": [], "internal_metadata": "omit",
        }
        self.env = {
            "NEO4J_URI": "bolt://test.invalid:7687", "NEO4J_USER": "readonly",
            "NEO4J_PASSWORD": "secret-placeholder", "NEO4J_DATABASE": "scifact",
        }
        contexts.enter_context(patch.dict(os.environ, self.env, clear=True))
        neo4j = ModuleType("neo4j")
        neo4j.READ_ACCESS = "READ"
        neo4j.GraphDatabase = MagicMock()
        errors = ModuleType("neo4j.exceptions")
        errors.DriverError = type("DriverError", (Exception,), {})
        errors.Neo4jError = type("Neo4jError", (Exception,), {})
        contexts.enter_context(patch.dict(sys.modules, {"neo4j": neo4j, "neo4j.exceptions": errors}))
        self.make_driver = neo4j.GraphDatabase.driver
        self.driver = self.make_driver.return_value.__enter__.return_value
        self.session = self.driver.session.return_value.__enter__.return_value
        self.tx = self.session.begin_transaction.return_value
        self.plan = MagicMock()
        self.plan.consume.return_value = summary()
        self.result = MagicMock()
        self.result.consume.return_value = summary()
        self.result.keys.return_value = tuple(self.row)
        self.result.__iter__.return_value = [self.row]
        self.tx.run.side_effect = [self.plan, self.result]
        self.driver_error = errors.DriverError

    def cli(self, *args):
        stdout, stderr = streams.StringIO(), streams.StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            code = neo4j_export.main(args)
        return code, stdout.getvalue(), stderr.getvalue()

    def assert_unpublished(self):
        self.assertEqual(set(self.directory.iterdir()), {self.corpus})

    def test_export_uses_read_transaction_and_publishes_validated_fields(self):
        self.assertEqual(neo4j_export.export(self.corpus, self.output), 1)
        self.make_driver.assert_called_once_with(
            self.env["NEO4J_URI"], auth=("readonly", self.env["NEO4J_PASSWORD"]),
            warn_notification_severity="OFF",
        )
        self.driver.session.assert_called_once_with(database="scifact", default_access_mode="READ")
        self.assertEqual([call.args[0] for call in self.tx.run.call_args_list], [
            "EXPLAIN\n" + neo4j_export.DEFAULT_QUERY, neo4j_export.DEFAULT_QUERY,
        ])
        self.tx.close.assert_called_once_with()
        self.tx.commit.assert_not_called()
        data = self.output.read_text(encoding="utf-8")
        self.assertIn("β-cell activity", data)
        self.assertEqual(json.loads(data), {
            key: value for key, value in self.row.items() if key not in {"conditions", "internal_metadata"}
        })
        self.assertEqual(io.load(self.corpus, self.output)[1][0]["conditions"], [])

    def test_custom_query_and_default_template_cli(self):
        code, printed, error = self.cli("--print-query")
        self.assertEqual((code, printed, error), (0, neo4j_export.DEFAULT_QUERY, ""))
        self.make_driver.assert_not_called()
        query = ("MATCH (r:Study) RETURN r.id AS id, r.doc AS doc_id, r.sentence AS sent_id, "
                 "r.exposure AS subject, r.effect AS relation, r.outcome AS object")
        query_file = self.directory / "export.cypher"
        query_file.write_text(query + "\n", encoding="utf-8-sig")
        code, printed, error = self.cli(
            "--corpus", str(self.corpus), "--output", str(self.output), "--query-file", str(query_file),
        )
        self.assertEqual((code, printed, error), (0, "已导出并校验 1 条研究发现\n", ""))
        self.assertEqual([call.args[0] for call in self.tx.run.call_args_list], ["EXPLAIN\n" + query, query])

    def test_preflight_rejects_non_read_or_unclassified_query(self):
        for query_type in ("rw", "w", "s", None):
            with self.subTest(query_type=query_type):
                self.tx.run.reset_mock()
                self.tx.run.side_effect = [self.plan, self.result]
                self.plan.consume.return_value = summary(query_type)
                with self.assertRaisesRegex(neo4j_export.ExportError, "只读"):
                    neo4j_export.export(self.corpus, self.output)
                self.tx.run.assert_called_once()
                self.tx.commit.assert_not_called()
                self.assert_unpublished()

    def test_execution_updates_prevent_publication(self):
        self.result.consume.return_value = summary(system_updates=True)
        with self.assertRaisesRegex(neo4j_export.ExportError, "只读"):
            neo4j_export.export(self.corpus, self.output)
        self.tx.close.assert_called_once_with()
        self.tx.commit.assert_not_called()
        self.assert_unpublished()

    def test_invalid_original_sentence_prevents_publication(self):
        self.row["text"] = "Rewritten sentence."
        with self.assertRaisesRegex(neo4j_export.ExportError, "未通过接口校验"):
            neo4j_export.export(self.corpus, self.output)
        self.assert_unpublished()

    def test_missing_required_column_rejected_even_with_no_rows(self):
        self.result.keys.return_value = ("id",)
        self.result.__iter__.return_value = []
        with self.assertRaisesRegex(neo4j_export.ExportError, "缺少必填列"):
            neo4j_export.export(self.corpus, self.output)
        self.assert_unpublished()

    def test_empty_valid_result_exports_empty_file(self):
        self.result.__iter__.return_value = []
        self.assertEqual(neo4j_export.export(self.corpus, self.output), 0)
        self.assertEqual(self.output.read_bytes(), b"")

    def test_existing_file_and_dangling_symlink_are_untouched(self):
        self.output.write_text("original", encoding="utf-8")
        with self.assertRaisesRegex(neo4j_export.ExportError, "已存在"):
            neo4j_export.export(self.corpus, self.output)
        self.assertEqual(self.output.read_text(encoding="utf-8"), "original")
        self.output.unlink()
        missing = self.directory / "missing.jsonl"
        self.output.symlink_to(missing)
        with self.assertRaisesRegex(neo4j_export.ExportError, "已存在"):
            neo4j_export.export(self.corpus, self.output)
        self.assertEqual(self.output.readlink(), missing)
        self.make_driver.assert_not_called()

    def test_racing_file_is_not_overwritten(self):
        real_load = io.load

        def race(corpus, staged):
            data = real_load(corpus, staged)
            self.output.write_text("created by another process", encoding="utf-8")
            return data

        with patch.object(io, "load", side_effect=race):
            with self.assertRaisesRegex(neo4j_export.ExportError, "已存在"):
                neo4j_export.export(self.corpus, self.output)
        self.assertEqual(self.output.read_text(encoding="utf-8"), "created by another process")
        self.assertEqual(set(self.directory.iterdir()), {self.corpus, self.output})

    def test_driver_error_is_redacted(self):
        self.tx.run.side_effect = self.driver_error(
            f"{self.env['NEO4J_URI']} {self.env['NEO4J_PASSWORD']} private query"
        )
        code, printed, error = self.cli("--output", str(self.output), "--corpus", str(self.corpus))
        self.assertEqual(code, 1)
        self.assertEqual(printed, "")
        self.assertIn("Neo4j 连接或查询失败", error)
        for secret in (self.env["NEO4J_URI"], self.env["NEO4J_PASSWORD"], "private query"):
            self.assertNotIn(secret, error)
        self.assert_unpublished()

    def test_optional_driver_is_lazy(self):
        with patch.dict(sys.modules, {"neo4j": None}):
            self.assertEqual(self.cli("--print-query")[0], 0)
            code, printed, error = self.cli(
                "--output", str(self.output), "--corpus", str(self.corpus),
            )
        self.assertEqual(code, 1)
        self.assertEqual(printed, "")
        self.assertIn("安装 Neo4j 官方 Python 驱动", error)
        self.assert_unpublished()


if __name__ == "__main__":
    unittest.main()
