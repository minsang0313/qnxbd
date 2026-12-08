"""Shared helpers: build throw-away source trees and run qnxbd on them."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from typing import Dict, Iterable, List, Optional

from qnxbd.model import build_tree
from qnxbd.rules import run_rules

CLEAN_COMMON = """ifndef QCONFIG
QCONFIG=qconfig.mk
endif
include $(QCONFIG)

define PINFO
PINFO DESCRIPTION={description}
endef

INSTALLDIR={installdir}
NAME={name}
{extra}
include $(MKFILES_ROOT)/qtargets.mk
"""

CLEAN_MAIN = """#include <stdio.h>

int main(void)
{{
    printf("hello\\n");
    return 0;
}}
"""


def write_tree(root: Path, files: Dict[str, str]) -> Path:
    for rel, text in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return root


def recurse_makefile(level: str) -> str:
    return f"LIST={level}\n\ninclude recurse.mk\n"


def project(name: str, kind: str = "exe", platforms: Iterable[str] = ("aarch64le",),
            variants: Optional[Iterable[str]] = None,
            extra_common: str = "", os_name: str = "nto",
            description: str = "test module") -> Dict[str, str]:
    """A convention-clean single-project tree, ready to be mutated by a test."""
    variants = list(variants) if variants else (["o"] if kind == "exe" else ["a", "so"])
    installdir = "usr/bin" if kind == "exe" else "usr/lib"
    if kind == "lib" and "SO_VERSION" not in extra_common:
        extra_common = "SO_VERSION=1\n" + extra_common
    files: Dict[str, str] = {
        f"{name}/common.mk": CLEAN_COMMON.format(
            name=name, description=description, installdir=installdir,
            extra=extra_common),
        f"{name}/Makefile": recurse_makefile("OS"),
    }
    if kind == "exe":
        files[f"{name}/{name}.use"] = f"usage: {name}\n"
        files[f"{name}/main.c"] = CLEAN_MAIN
    for platform in platforms:
        files[f"{name}/{os_name}/{platform}/Makefile"] = recurse_makefile("VARIANT")
        for variant in variants:
            files[f"{name}/{os_name}/{platform}/{variant}/Makefile"] = \
                "include ../../../common.mk\n"
    files[f"{name}/{os_name}/Makefile"] = recurse_makefile("CPU")
    return files


class TreeTestCase(unittest.TestCase):
    maxDiff = None

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def build(self, files: Dict[str, str]) -> Path:
        return write_tree(self.root, files)

    def scan(self, files: Optional[Dict[str, str]] = None) -> List:
        if files is not None:
            self.build(files)
        tree = build_tree(self.root)
        return run_rules(tree, self.root)

    def rule_ids(self, files: Optional[Dict[str, str]] = None) -> List[str]:
        return [d.rule_id for d in self.scan(files)]

    def findings(self, files: Optional[Dict[str, str]] = None):
        return self.scan(files)
