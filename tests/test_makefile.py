"""Parser and expansion tests: the subset of make that QNX buildfiles use."""

from __future__ import annotations

import unittest
from pathlib import Path

from qnxbd.makefile import (
    VarTable,
    evaluate_file,
    logical_lines,
    parse_statements,
    strip_comment,
)


class ExpansionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.table = VarTable()
        self.table.set("NAME", "sensor_svc")
        self.table.set("PROJECT", "sensor")
        self.table.set("EMPTY", "")

    def test_simple_reference(self):
        self.assertEqual(self.table.expand("$(NAME).use"), "sensor_svc.use")

    def test_braces_and_nesting(self):
        self.table.set("DIR", "/opt/$(NAME)")
        self.assertEqual(self.table.expand("${DIR}/bin"), "/opt/sensor_svc/bin")

    def test_dollar_escape(self):
        self.assertEqual(self.table.expand("cost: $$5"), "cost: $5")

    def test_undefined_is_empty(self):
        self.assertEqual(self.table.expand("[$(MISSING)]"), "[]")

    def test_dir_and_notdir(self):
        self.assertEqual(self.table.expand("$(dir a/b/c.c d.c)"), "a/b/ ./")
        self.assertEqual(self.table.expand("$(notdir a/b/c.c d.c)"), "c.c d.c")

    def test_basename_suffix(self):
        self.assertEqual(self.table.expand("$(basename src/a.c src/b.cc)"), "src/a src/b")
        self.assertEqual(self.table.expand("$(suffix a.c b)"), ".c")

    def test_patsubst_and_subst(self):
        self.table.set("SRCS", "a.c b.c")
        self.assertEqual(self.table.expand("$(SRCS:.c=.o)"), "a.o b.o")
        self.assertEqual(self.table.expand("$(patsubst %.c,%.o,$(SRCS))"), "a.o b.o")
        self.assertEqual(self.table.expand("$(subst _,-,a_b_c)"), "a-b-c")

    def test_filter(self):
        self.table.set("VARIANTS", "o so g.le be")
        self.assertEqual(self.table.expand("$(filter so%,$(VARIANTS))"), "so")
        self.assertEqual(self.table.expand("$(filter-out o,$(VARIANTS))"), "so g.le be")

    def test_if_and_findstring(self):
        self.assertEqual(self.table.expand("$(if $(NAME),yes,no)"), "yes")
        self.assertEqual(self.table.expand("$(if $(EMPTY),yes,no)"), "no")
        self.assertEqual(self.table.expand('$(findstring nto,$(PROJECT))'), "")

    def test_addprefix_addsuffix_word_functions(self):
        self.assertEqual(self.table.expand("$(addprefix -I,a b)"), "-Ia -Ib")
        self.assertEqual(self.table.expand("$(addsuffix .o,a b)"), "a.o b.o")
        self.assertEqual(self.table.expand("$(words a b c)"), "3")
        self.assertEqual(self.table.expand("$(firstword a b) words"), "a words")
        self.assertEqual(self.table.expand("$(lastword a b)"), "b")
        self.assertEqual(self.table.expand("$(word 2,a b c)"), "b")

    def test_foreach_and_call(self):
        self.table.set("DIRS", "x y")
        self.assertEqual(self.table.expand("$(foreach d,$(DIRS),-I$(d))"), "-Ix -Iy")
        self.table.set("rwildcard", "$(wildcard $1/*.$2)")
        # wildcard is deliberately not executed, so the call yields nothing
        self.assertEqual(self.table.expand("$(call rwildcard,src,c)"), "")
        self.assertTrue(self.table.notes)

    def test_origin(self):
        self.assertEqual(self.table.expand("$(origin NAME)"), "file")
        self.assertEqual(self.table.expand("$(origin NOPE)"), "undefined")

    def test_flavours(self):
        table = VarTable()
        table.set("A", "one")
        table.set("B", "$(A)")
        table.set("A", "two")
        self.assertEqual(table.raw("B"), "two")      # recursive: late binding
        table.set("C", table.expand("$(A)"), "simple")
        table.set("A", "three")
        self.assertEqual(table.raw("C"), "two")      # simple: early binding

    def test_append(self):
        table = VarTable()
        table.append("LIBS", "screen")
        table.append("LIBS", "cairo")
        self.assertEqual(table.raw("LIBS"), "screen cairo")
        table.set("X", "a", "simple")
        table.append("X", "b")
        self.assertEqual(table.raw("X"), "a b")


class ParsingTests(unittest.TestCase):
    def test_continuation_joins_lines(self):
        lines = logical_lines("LIBS += screen \\\n        cairo\nNAME=x\n")
        self.assertEqual(len(lines), 2)
        self.assertEqual(lines[0], (1, "LIBS += screen         cairo"))

    def test_comments(self):
        self.assertEqual(strip_comment("LIBS+=m # default").strip(), "LIBS+=m")
        self.assertEqual(strip_comment(r"CCFLAGS=-DX=\#1"), r"CCFLAGS=-DX=\#1")

    def test_assignment_kinds(self):
        stmts = parse_statements("A = 1\nB := 2\nC ?= 3\nD += 4\n")
        self.assertEqual([s.op for s in stmts], ["=", ":=", "?=", "+="])

    def test_define_block(self):
        text = "define PINFO\nPINFO DESCRIPTION=x\nPINFO NAME=y\nendef\n"
        stmts = parse_statements(text)
        self.assertEqual(stmts[0].name, "PINFO")
        self.assertIn("PINFO DESCRIPTION=x", stmts[0].body)

    def test_recipe_is_not_an_assignment(self):
        stmts = parse_statements("all:\n\t$(CC) -o $@ $<\n")
        self.assertEqual(stmts[0].__class__.__name__, "Rule")
        self.assertEqual(stmts[1].__class__.__name__, "Recipe")


class EvaluateFileTests(unittest.TestCase):
    def setUp(self) -> None:
        import tempfile
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_conditional_paths(self):
        path = self.dir / "Makefile"
        path.write_text(
            "TARGET=x86_64\n"
            "ifeq ($(TARGET),x86_64)\n"
            "NAME=fast\n"
            "else\n"
            "NAME=slow\n"
            "endif\n"
            "ifdef NOT_SET\n"
            "MISSING=1\n"
            "endif\n", encoding="utf-8")
        table = VarTable()
        evaluate_file(path, table)
        self.assertEqual(table.raw("NAME"), "fast")
        self.assertEqual(table.raw("MISSING"), "")

    def test_nested_conditionals(self):
        path = self.dir / "common.mk"
        path.write_text(
            "ifdef A\n"
            "  ifdef B\n"
            "VALUE=ab\n"
            "  else\n"
            "VALUE=a\n"
            "  endif\n"
            "endif\n", encoding="utf-8")
        table = VarTable()
        table.set("A", "1")
        evaluate_file(path, table)
        self.assertEqual(table.raw("VALUE"), "a")

    def test_include_is_followed(self):
        (self.dir / "common.mk").write_text("NAME=from_common\n", encoding="utf-8")
        path = self.dir / "Makefile"
        path.write_text("include common.mk\nEXTRA=1\n", encoding="utf-8")
        table = VarTable()
        ev = evaluate_file(path, table)
        self.assertEqual(table.raw("NAME"), "from_common")
        self.assertTrue(any(rec.resolved for rec in ev.includes))

    def test_framework_include_is_recorded_not_required(self):
        path = self.dir / "common.mk"
        path.write_text("include $(MKFILES_ROOT)/qtargets.mk\n", encoding="utf-8")
        table = VarTable()
        ev = evaluate_file(path, table)
        self.assertIn("qtargets.mk", ev.framework_includes)
        self.assertTrue(ev.has_include("qtargets.mk"))

    def test_missing_local_include_is_recorded(self):
        path = self.dir / "Makefile"
        path.write_text("include ../../common.mk\n", encoding="utf-8")
        table = VarTable()
        ev = evaluate_file(path, table)
        self.assertTrue(any("common.mk" in rec.expr for rec in ev.missing_includes))

    def test_include_cycle_is_stopped(self):
        a = self.dir / "a.mk"
        b = self.dir / "b.mk"
        a.write_text("include b.mk\n", encoding="utf-8")
        b.write_text("include a.mk\n", encoding="utf-8")
        table = VarTable()
        ev = evaluate_file(a, table)
        self.assertTrue(any("cycle" in note for note in ev.notes))


if __name__ == "__main__":
    unittest.main()
