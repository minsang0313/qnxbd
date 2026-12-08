"""Tests for `qnxbd init`: the generated tree must lint clean."""

from __future__ import annotations

import unittest
from pathlib import Path

from qnxbd.cli import main
from qnxbd.initgen import plan as make_plan
from qnxbd.model import build_tree
from qnxbd.rules import run_rules

from .helpers import TreeTestCase


class InitTests(TreeTestCase):
    def test_executable_tree_is_clean(self):
        target = self.root / "demo"
        plan = make_plan("demo", target, kind="exe", platforms=("aarch64le", "x86_64"))
        plan.write()
        tree = build_tree(target)
        diagnostics = run_rules(tree, target)
        self.assertEqual([d.to_dict() for d in diagnostics], [])
        self.assertEqual(len(tree.projects), 1)
        self.assertEqual(len(tree.modules), 2)

    def test_library_tree_is_clean_and_builds_shared_objects(self):
        target = self.root / "libdemo"
        plan = make_plan("libdemo", target, kind="lib")
        plan.write()
        tree = build_tree(target)
        kinds = sorted({m.kind for m in tree.modules})
        self.assertEqual(kinds, ["shared", "static"])
        diagnostics = run_rules(tree, target)
        self.assertEqual([d.to_dict() for d in diagnostics], [])

    def test_expected_files_exist(self):
        target = self.root / "demo"
        plan = make_plan("demo", target).write()
        for rel in ("common.mk", "Makefile", "demo.use", "demo.c",
                    "nto/Makefile", "nto/aarch64le/Makefile",
                    "nto/aarch64le/o/Makefile", "README.md", ".gitignore"):
            self.assertTrue((target / rel).is_file(), rel)

    def test_common_mk_has_the_four_documented_lines(self):
        target = self.root / "demo"
        plan = make_plan("demo", target).write()
        text = (target / "common.mk").read_text(encoding="utf-8")
        self.assertTrue(text.startswith(
            "ifndef QCONFIG\nQCONFIG=qconfig.mk\nendif\ninclude $(QCONFIG)\n"))
        self.assertTrue(text.rstrip().endswith("include $(MKFILES_ROOT)/qtargets.mk"))

    def test_refuses_to_overwrite_without_force(self):
        target = self.root / "demo"
        plan = make_plan("demo", target).write()
        (target / "common.mk").write_text("# local edit\n", encoding="utf-8")
        again = make_plan("demo", target)
        self.assertTrue(again.conflicts())
        self.assertFalse(any(str(p).endswith("common.mk") for p in
                             [p for p in again.write(force=False)]))
        self.assertEqual((target / "common.mk").read_text(encoding="utf-8"),
                         "# local edit\n")

    def test_cli_init_creates_a_clean_tree(self):
        target = self.root / "cli_demo"
        code = main(["init", "cli_demo", "--dir", str(target)])
        self.assertEqual(code, 0)
        tree = build_tree(target)
        self.assertEqual([d.to_dict() for d in run_rules(tree, target)], [])

    def test_cli_init_platforms(self):
        target = self.root / "p"
        code = main(["init", "p", "--dir", str(target),
                     "--platform", "aarch64le"])
        self.assertEqual(code, 0)
        tree = build_tree(target)
        self.assertEqual({m.variant.cpu for m in tree.modules}, {"aarch64le"})


if __name__ == "__main__":
    unittest.main()
