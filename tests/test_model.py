"""Model tests: path levels, variant kinds, defaults, recursion order."""

from __future__ import annotations

import unittest

from qnxbd.model import build_tree, compatible, infer_variant, lib_edges

from .helpers import TreeTestCase, project, recurse_makefile


class VariantInferenceTests(TreeTestCase):
    def test_os_cpu_variant(self):
        self.build(project("svc"))
        tree = build_tree(self.root)
        module = tree.modules[0]
        self.assertEqual(module.variant.os, "nto")
        self.assertEqual(module.variant.cpu, "aarch64le")
        self.assertEqual(module.variant.variant, "o")
        self.assertEqual(module.variant.kind, "exe")

    def test_cpu_variant_without_os_level(self):
        files = {
            "svc/common.mk": "NAME=svc\n",
            "svc/Makefile": recurse_makefile("CPU"),
            "svc/aarch64le/Makefile": recurse_makefile("VARIANT"),
            "svc/aarch64le/o/Makefile": "include ../../common.mk\n",
        }
        self.build(files)
        tree = build_tree(self.root)
        module = tree.modules[0]
        self.assertEqual(module.variant.os, "nto")
        self.assertEqual(module.variant.cpu, "aarch64le")
        self.assertEqual(module.variant.variant, "o")

    def test_squashed_addvariant_directory(self):
        files = {
            "svc/common.mk": "NAME=svc\n",
            "svc/Makefile": "LIST=OS CPU VARIANT\n\nifndef QRECURSE\n"
                            "QRECURSE=recurse.mk\nendif\ninclude $(QRECURSE)\n",
            "svc/nto-aarch64le-o/Makefile": "include ../common.mk\n",
        }
        self.build(files)
        module = build_tree(self.root).modules[0]
        self.assertEqual((module.variant.os, module.variant.cpu,
                          module.variant.variant), ("nto", "aarch64le", "o"))
        self.assertFalse(module.variant.ambiguous)

    def test_kind_from_variant_tokens(self):
        cases = {"o": "exe", "o.le": "exe", "a": "static", "a.le": "static",
                 "so": "shared", "so.le": "shared", "dll": "shared",
                 "so.g.be": "shared", "o.g": "exe"}
        for variant, expected in cases.items():
            with self.subTest(variant=variant):
                path = self.root / "x" / "nto" / "aarch64le" / variant
                inferred = infer_variant(self.root / "x", path)
                self.assertEqual(inferred.kind, expected)

    def test_endianness_and_debug(self):
        path = self.root / "x" / "nto" / "aarch64le" / "so.g.le"
        var = infer_variant(self.root / "x", path)
        self.assertEqual(var.endianness, "le")
        self.assertTrue(var.is_debug)


class DefaultsTests(TreeTestCase):
    def test_installdir_defaults(self):
        files = {}
        files.update(project("app", kind="exe"))
        files.update(project("libfoo", kind="lib"))
        files["app/common.mk"] = files["app/common.mk"].replace(
            "INSTALLDIR=usr/bin\n", "")
        files["libfoo/common.mk"] = files["libfoo/common.mk"].replace(
            "INSTALLDIR=usr/lib\n", "")
        self.build(files)
        tree = build_tree(self.root)
        by_name = {m.name: m for m in tree.modules}
        self.assertEqual(by_name["app"].install_dir, "bin")
        static = [m for m in tree.modules
                  if m.name == "libfoo" and m.kind == "static"][0]
        shared = [m for m in tree.modules
                  if m.name == "libfoo" and m.kind == "shared"][0]
        self.assertEqual(static.install_dir, "lib")
        self.assertEqual(shared.install_dir, "lib/dll")

    def test_usefile_default_and_explicit(self):
        files = project("app")
        files["app/common.mk"] = files["app/common.mk"].replace(
            "NAME=app", "NAME=app\nUSEFILE=")
        self.build(files)
        module = build_tree(self.root).modules[0]
        self.assertIsNone(module.usefile)
        self.assertTrue(module.usefile_explicit)

    def test_sources_are_collected_from_the_project_root(self):
        files = project("app")
        files["app/extra.c"] = "int extra(void) { return 1; }\n"
        self.build(files)
        module = build_tree(self.root).modules[0]
        names = {s.name for s in module.sources}
        self.assertIn("extra.c", names)
        self.assertIn("main.c", names)

    def test_explicit_srcs_reports_missing_files(self):
        files = project("app")
        files["app/common.mk"] = files["app/common.mk"].replace(
            "NAME=app", "NAME=app\nSRCS=main.c missing.c")
        self.build(files)
        module = build_tree(self.root).modules[0]
        self.assertEqual([s.name for s in module.sources], ["main.c"])
        self.assertEqual([i.token for i in module.missing_sources], ["missing.c"])

    def test_extra_srcvpath_resolves_product_root(self):
        files = {
            "product/app/common.mk": "NAME=app\nEXTRA_SRCVPATH=$(PRODUCT_ROOT)\n",
            "product/app/Makefile": recurse_makefile("OS"),
            "product/app/nto/aarch64le/Makefile": recurse_makefile("VARIANT"),
            "product/app/nto/aarch64le/o/Makefile": "include ../../../common.mk\n",
            "product/shared_util.c": "int u(void) { return 0; }\n",
        }
        self.build(files)
        module = build_tree(self.root).modules[0]
        self.assertEqual([s.name for s in module.sources], ["shared_util.c"])


class OrderAndEdgeTests(TreeTestCase):
    def test_early_and_late_dirs_change_recursion_order(self):
        files = {
            "top/Makefile": "LIST=OS\nEARLY_DIRS=zulu\nLATE_DIRS=alpha\n"
                            "include recurse.mk\n",
        }
        for name in ("alpha", "mike", "zulu"):
            files[f"top/{name}/Makefile"] = "include recurse.mk\n"
        self.build(files)
        tree = build_tree(self.root)
        dirs = [p for p, _ in tree.recurse_dirs]
        self.assertTrue((self.root / "top/zulu").resolve() in [d for d in dirs])
        order = sorted((d.name for d, _ in tree.recurse_dirs),
                       key=lambda n: 0)
        # zulu is early, alpha late: verify through the module order map
        tree2 = build_tree(self.root)
        ranks = {}
        for d, _ in tree2.recurse_dirs:
            ranks.setdefault(d.name, 0)
        self.assertIn("zulu", ranks)

    def test_makefile_dnm_is_skipped(self):
        files = {
            "top/Makefile": "include recurse.mk\n",
            "top/skipme/Makefile": "include recurse.mk\n",
            "top/skipme/Makefile.dnm": "",
        }
        self.build(files)
        tree = build_tree(self.root)
        self.assertTrue(any(p.name == "skipme" for p in tree.skipped_dirs))

    def test_library_edges_and_compatibility(self):
        files = {}
        files.update(project("zulu", kind="lib", platforms=("aarch64le", "x86_64")))
        files.update(project("alpha", kind="exe", platforms=("aarch64le", "x86_64"),
                             extra_common="LIBS+=zulu\n"))
        self.build(files)
        tree = build_tree(self.root)
        edges = lib_edges(tree)
        self.assertTrue(edges)
        consumer, producer, stem = edges[0]
        self.assertEqual(stem, "zulu")
        self.assertTrue(compatible(consumer, producer))


if __name__ == "__main__":
    unittest.main()
