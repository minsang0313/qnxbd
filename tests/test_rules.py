"""One test per rule, plus trees that must stay clean."""

from __future__ import annotations

import unittest

from .helpers import TreeTestCase, project, recurse_makefile

SYSTEM_LIBS = "LIBS+=screen\n"


class StructureRules(TreeTestCase):
    def test_qbd101_missing_qtargets(self):
        files = project("app")
        files["app/common.mk"] = files["app/common.mk"].replace(
            "include $(MKFILES_ROOT)/qtargets.mk\n", "")
        self.assertIn("QBD101", self.rule_ids(files))

    def test_qbd102_missing_qconfig_block(self):
        files = project("app")
        files["app/common.mk"] = files["app/common.mk"].replace(
            "ifndef QCONFIG\nQCONFIG=qconfig.mk\nendif\ninclude $(QCONFIG)\n\n", "")
        self.assertIn("QBD102", self.rule_ids(files))

    def test_qbd103_bottom_level_recurses(self):
        files = project("app")
        files["app/nto/aarch64le/o/Makefile"] = "LIST=VARIANT\n\ninclude recurse.mk\n"
        ids = self.rule_ids(files)
        self.assertIn("QBD103", ids)

    def test_qbd104_project_without_variants(self):
        files = project("app")
        for key in list(files):
            if key.startswith("app/nto/"):
                del files[key]
        self.assertIn("QBD104", self.rule_ids(files))

    def test_qbd105_missing_list_tag(self):
        files = project("app")
        files["app/Makefile"] = "include recurse.mk\n"
        self.assertIn("QBD105", self.rule_ids(files))

    def test_qbd106_common_include_does_not_resolve(self):
        files = {
            "app/Makefile": "include recurse.mk\n",
            "app/nto/aarch64le/o/Makefile": "include ../../common.mk\n",
        }
        self.assertIn("QBD106", self.rule_ids(files))

    def test_qbd108_missing_local_include(self):
        files = project("app")
        files["app/common.mk"] = files["app/common.mk"].replace(
            "include $(QCONFIG)", "include $(QCONFIG)\ninclude config.mk")
        self.assertIn("QBD108", self.rule_ids(files))


class ModuleRules(TreeTestCase):
    def test_qbd201_libs_with_dash_l(self):
        files = project("app", extra_common="LIBS+=-lscreen -lcairo\n")
        findings = self.findings(files)
        ids = [d.rule_id for d in findings]
        self.assertIn("QBD201", ids)
        fixable = [d for d in findings if d.rule_id == "QBD201"][0]
        self.assertIsNotNone(fixable.fix)

    def test_qbd202_empty_name(self):
        files = project("app")
        files["app/common.mk"] = files["app/common.mk"].replace("NAME=app", "NAME=")
        self.assertIn("QBD202", self.rule_ids(files))

    def test_qbd203_absolute_installdir(self):
        files = project("app")
        files["app/common.mk"] = files["app/common.mk"].replace(
            "INSTALLDIR=usr/bin", "INSTALLDIR=/usr/bin")
        self.assertIn("QBD203", self.rule_ids(files))

    def test_qbd204_unusual_installdir(self):
        files = project("app")
        files["app/common.mk"] = files["app/common.mk"].replace(
            "INSTALLDIR=usr/bin", "INSTALLDIR=usr/share/app")
        self.assertIn("QBD204", self.rule_ids(files))

    def test_qbd205_missing_usefile(self):
        files = project("app")
        del files["app/app.use"]
        self.assertIn("QBD205", self.rule_ids(files))

    def test_qbd206_pinfo_without_description(self):
        files = project("app")
        files["app/common.mk"] = files["app/common.mk"].replace(
            "PINFO DESCRIPTION=test module", "PINFO NAME=app")
        self.assertIn("QBD206", self.rule_ids(files))

    def test_qbd207_cxx_without_cxxflags(self):
        files = project("app", extra_common="CCFLAGS+=-Wall\n")
        files["app/helper.cc"] = "int helper() { return 1; }\n"
        self.assertIn("QBD207", self.rule_ids(files))

    def test_qbd208_missing_extra_srcvpath(self):
        files = project("app", extra_common="EXTRA_SRCVPATH=nosuchdir\n")
        self.assertIn("QBD208", self.rule_ids(files))

    def test_qbd209_missing_srcs_entry(self):
        files = project("app", extra_common="SRCS=main.c ghost.c\n")
        self.assertIn("QBD209", self.rule_ids(files))

    def test_qbd210_stale_exclude_objs(self):
        files = project("app", extra_common="EXCLUDE_OBJS=ghost.o\n")
        self.assertIn("QBD210", self.rule_ids(files))


class VariantRules(TreeTestCase):
    def test_qbd301_shared_without_so_version(self):
        files = project("libx", kind="lib")
        files["libx/common.mk"] = files["libx/common.mk"].replace("SO_VERSION=1\n", "")
        self.assertIn("QBD301", self.rule_ids(files))

    def test_qbd302_invalid_variant_name(self):
        files = project("app", variants=["o@bad"])
        self.assertIn("QBD302", self.rule_ids(files))

    def test_qbd303_ambiguous_variant_path(self):
        files = {
            "app/common.mk": project("app")["app/common.mk"],
            "app/Makefile": "include recurse.mk\n",
            "app/aarch64le/Makefile": "include ../common.mk\n",
        }
        self.assertIn("QBD303", self.rule_ids(files))

    def test_qbd304_duplicate_variant(self):
        files = project("app")
        files["app/aarch64le/o/Makefile"] = "include ../../common.mk\n"
        self.assertIn("QBD304", self.rule_ids(files))

    def test_qbd305_install_collision(self):
        first = project("p1")
        second = project("p2")
        for key in list(second):
            second[key] = second[key].replace("NAME=p2", "NAME=svc")
        first = {k: v.replace("NAME=p1", "NAME=svc") for k, v in first.items()}
        files = {**first, **second}
        self.assertIn("QBD305", self.rule_ids(files))

    def test_qbd306_library_installed_in_bin(self):
        files = project("libx", kind="lib")
        files["libx/common.mk"] = files["libx/common.mk"].replace(
            "INSTALLDIR=usr/lib", "INSTALLDIR=usr/bin")
        self.assertIn("QBD306", self.rule_ids(files))

    def test_qbd307_endian_variant_on_x86(self):
        files = project("app", platforms=("x86_64",), variants=["o.le"])
        self.assertIn("QBD307", self.rule_ids(files))

    def test_qbd308_variant_coverage_gap(self):
        files = {
            "libx/common.mk": project("libx", kind="lib")["libx/common.mk"],
            "libx/Makefile": "LIST=OS\n\ninclude recurse.mk\n",
            "libx/nto/Makefile": "LIST=CPU\n\ninclude recurse.mk\n",
            "libx/nto/aarch64le/Makefile": "LIST=VARIANT\n\ninclude recurse.mk\n",
            "libx/nto/x86_64/Makefile": "LIST=VARIANT\n\ninclude recurse.mk\n",
            "libx/nto/aarch64le/a/Makefile": "include ../../../common.mk\n",
            "libx/nto/aarch64le/so/Makefile": "include ../../../common.mk\n",
            "libx/nto/x86_64/a/Makefile": "include ../../../common.mk\n",
        }
        self.assertIn("QBD308", self.rule_ids(files))


class LinkRules(TreeTestCase):
    def test_qbd401_project_cycle(self):
        files = {}
        files.update(project("alpha", kind="lib", extra_common="LIBS+=beta\n"))
        files.update(project("beta", kind="lib", extra_common="LIBS+=alpha\n"))
        ids = self.rule_ids(files)
        self.assertIn("QBD401", ids)

    def test_qbd402_producer_recursed_later(self):
        files = {}
        files.update(project("zulu", kind="lib"))
        files.update(project("alpha", kind="exe", extra_common="LIBS+=zulu\n"))
        self.assertIn("QBD402", self.rule_ids(files))

    def test_qbd402_is_silent_when_order_is_right(self):
        files = {}
        files.update(project("aalib", kind="lib"))
        files.update(project("zapp", kind="exe", extra_common="LIBS+=aalib\n"))
        ids = self.rule_ids(files)
        self.assertNotIn("QBD402", ids)
        self.assertNotIn("QBD403", ids)

    def test_qbd403_library_missing_for_target(self):
        files = {}
        files.update(project("aalib", kind="lib", platforms=("x86_64",)))
        files.update(project("zapp", kind="exe", platforms=("aarch64le",),
                             extra_common="LIBS+=aalib\n"))
        self.assertIn("QBD403", self.rule_ids(files))

    def test_qbd404_ambiguous_library(self):
        files = {}
        files.update(project("u1", kind="lib"))
        files.update(project("u2", kind="lib"))
        for key in list(files):
            if key.startswith("u1/") or key.startswith("u2/"):
                files[key] = files[key].replace("NAME=u1", "NAME=util").replace(
                    "NAME=u2", "NAME=util")
        files.update(project("zapp", kind="exe", extra_common="LIBS+=util\n"))
        self.assertIn("QBD404", self.rule_ids(files))

    def test_qbd405_libpref_without_libs(self):
        files = project("app", extra_common="LIBPREF_m=-Bstatic\n")
        self.assertIn("QBD405", self.rule_ids(files))


class CleanTrees(TreeTestCase):
    def test_single_executable_is_clean(self):
        diagnostics = self.findings(project("app"))
        self.assertEqual([d.to_dict() for d in diagnostics], [])

    def test_library_and_consumer_are_clean(self):
        files = {}
        files.update(project("aalib", kind="lib"))
        files.update(project("zapp", kind="exe", extra_common="LIBS+=aalib\n"))
        self.assertEqual(self.rule_ids(files), [])

    def test_clean_tree_survives_qnx_style_comments_and_conditionals(self):
        files = project("app", extra_common=(
            "# third party tool path\n"
            "ifdef BUILD_STATIC\n"
            "LIBS+=m\n"
            "else\n"
            "LIBS+=m\n"
            "endif\n"))
        self.assertEqual(self.rule_ids(files), [])


if __name__ == "__main__":
    unittest.main()
