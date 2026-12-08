"""End-to-end tests for the command line interface."""

from __future__ import annotations

import io
import json
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from qnxbd import __version__
from qnxbd.cli import main
from qnxbd.model import build_tree
from qnxbd.rules import run_rules

from .helpers import TreeTestCase, project


def run(*args) -> tuple:
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = main([str(a) for a in args])
    return code, out.getvalue(), err.getvalue()


class ScanCommandTests(TreeTestCase):
    def test_clean_tree_exits_zero(self):
        self.build(project("app"))
        code, out, _ = run("scan", self.root)
        self.assertEqual(code, 0)
        self.assertIn("no findings", out)
        self.assertIn("qnxbd", out)

    def test_error_fails_by_default(self):
        files = project("app")
        files["app/common.mk"] = files["app/common.mk"].replace(
            "include $(MKFILES_ROOT)/qtargets.mk\n", "")
        self.build(files)
        code, out, _ = run("scan", self.root)
        self.assertEqual(code, 1)
        self.assertIn("QBD101", out)

    def test_fail_on_never(self):
        files = project("app")
        del files["app/app.use"]
        self.build(files)
        code, _, _ = run("scan", self.root, "--fail-on", "never")
        self.assertEqual(code, 0)

    def test_min_severity_hides_info(self):
        files = project("app")
        files["app/Makefile"] = "include recurse.mk\n"
        self.build(files)
        _, out, _ = run("scan", self.root, "--color", "never")
        self.assertIn("QBD105", out)
        _, filtered, _ = run("scan", self.root, "--color", "never",
                             "--min-severity", "warning")
        self.assertNotIn("QBD105", filtered)

    def test_rule_filter(self):
        files = project("app")
        del files["app/app.use"]
        self.build(files)
        _, out, _ = run("scan", self.root, "--rule", "QBD101")
        self.assertNotIn("QBD205", out)

    def test_json_schema(self):
        self.build(project("app"))
        code, out, _ = run("scan", self.root, "--format", "json")
        payload = json.loads(out)
        self.assertEqual(code, 0)
        self.assertEqual(payload["schema"], "qnxbd.report/1")
        self.assertEqual(payload["tool"]["version"], __version__)
        self.assertEqual(payload["summary"]["projects"], 1)
        self.assertIn("projects", payload)

    def test_sarif_output(self):
        files = project("app")
        del files["app/app.use"]
        self.build(files)
        _, out, _ = run("scan", self.root, "--format", "sarif")
        payload = json.loads(out)
        self.assertEqual(payload["version"], "2.1.0")
        rules = payload["runs"][0]["tool"]["driver"]["rules"]
        self.assertTrue(any(r["id"] == "QBD205" for r in rules))
        result = payload["runs"][0]["results"][0]
        self.assertIn("physicalLocation", result["locations"][0])

    def test_output_file(self):
        self.build(project("app"))
        target = self.root / "report.json"
        code, _, _ = run("scan", self.root, "--format", "json", "-o", target)
        self.assertEqual(code, 0)
        self.assertTrue(target.is_file())


class ReportCommandTests(TreeTestCase):
    def test_html_report_is_written(self):
        files = project("app")
        files["app/helper.c"] = "int h(void){return 1;}\n"
        self.build(files)
        target = self.root / "out" / "report.html"
        target.parent.mkdir()
        code, out, _ = run("report", self.root, "-o", target)
        self.assertEqual(code, 0)
        html = target.read_text(encoding="utf-8")
        self.assertIn("qnxbd", html)
        self.assertIn("Build matrix", html)
        self.assertIn("QBD101", html)          # rules table
        self.assertIn(str(self.root), html)
        self.assertIn('id="report-data"', html)

    def test_report_contains_diagnostic_json(self):
        files = project("app")
        del files["app/app.use"]
        self.build(files)
        target = self.root / "r.html"
        run("report", self.root, "-o", target)
        html = target.read_text(encoding="utf-8")
        self.assertIn("QBD205", html)


class FixCommandTests(TreeTestCase):
    def test_dry_run_does_not_write(self):
        files = project("app", extra_common="LIBS+=-lscreen\n")
        self.build(files)
        common = self.root / "app" / "common.mk"
        before = common.read_text(encoding="utf-8")
        code, out, _ = run("fix", self.root)
        self.assertEqual(code, 0)
        self.assertIn("--- a/app/common.mk", out)
        self.assertIn("LIBS+=screen", out)
        self.assertEqual(common.read_text(encoding="utf-8"), before)

    def test_apply_then_rescan_is_clean(self):
        files = project("app", extra_common="LIBS+=-lscreen -lm\n")
        self.build(files)
        code, out, _ = run("fix", self.root, "--apply")
        self.assertEqual(code, 0)
        self.assertIn("applied fixes", out)
        tree = build_tree(self.root)
        ids = [d.rule_id for d in run_rules(tree, self.root)]
        self.assertNotIn("QBD201", ids)

    def test_nothing_to_fix(self):
        self.build(project("app"))
        code, out, _ = run("fix", self.root)
        self.assertEqual(code, 0)
        self.assertIn("nothing to fix", out)


class OtherCommands(TreeTestCase):
    def test_rules_listing_and_json(self):
        code, out, _ = run("rules")
        self.assertEqual(code, 0)
        self.assertIn("QBD101", out)
        _, payload, _ = run("rules", "--format", "json")
        rules = json.loads(payload)
        self.assertTrue(all({"id", "severity", "title"} <= set(r) for r in rules))
        self.assertGreaterEqual(len(rules), 25)

    def test_explain(self):
        code, out, _ = run("explain", "QBD201")
        self.assertEqual(code, 0)
        self.assertIn("LIBS", out)
        self.assertIn("qnx.com", out)
        code, _, err = run("explain", "NOPE")
        self.assertEqual(code, 2)

    def test_matrix(self):
        self.build(project("app"))
        code, out, _ = run("matrix", self.root)
        self.assertEqual(code, 0)
        self.assertIn("nto/aarch64le/o", out)

    def test_graph_dot(self):
        files = {}
        files.update(project("aalib", kind="lib"))
        files.update(project("zapp", kind="exe", extra_common="LIBS+=aalib\n"))
        self.build(files)
        code, out, _ = run("graph", self.root)
        self.assertEqual(code, 0)
        self.assertIn("digraph", out)
        self.assertIn("aalib", out)

    def test_graph_svg_contains_nodes(self):
        self.build(project("app"))
        _, out, _ = run("graph", self.root, "--format", "svg")
        self.assertIn("<svg", out)
        self.assertIn("app", out)

    def test_version(self):
        code, out, _ = run("version")
        self.assertEqual(code, 0)
        self.assertIn(__version__, out)

    def test_missing_directory(self):
        code, _, err = run("scan", self.root / "nope")
        self.assertEqual(code, 2)
        self.assertIn("no such directory", err)


if __name__ == "__main__":
    unittest.main()
