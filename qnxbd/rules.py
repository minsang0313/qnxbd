"""Diagnostics, rule registry, and the checks qnxbd runs on a build tree.

Every rule carries a stable id, a default severity, an explanation and a link
to the QNX SDP 8.0 documentation that the rule encodes.  Rules never guess: if
a value cannot be resolved (for example a path built from ``$QNX_TARGET``),
the rule stays silent instead of inventing a finding.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Dict, Iterable, List, Optional, Sequence, Tuple

from .model import (
    FIXED_ENDIAN_CPUS,
    STANDARD_INSTALL_DIRS,
    Module,
    Tree,
    Variant,
    compatible,
    lib_edges,
)

SEVERITY_ORDER = {"error": 0, "warning": 1, "info": 2}

DOC = "https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.prog/topic/"

DOCS = {
    "conventions": DOC + "make_convent.html",
    "common.mk": DOC + "make_convent_COMMONMAN.html",
    "qtargets.mk": DOC + "make_convent_qtargets.mk.html",
    "qrules.mk": DOC + "make_convent_qrules.mk.html",
    "qconfig.mk": DOC + "make_convent_qconfig.mk.html",
    "variants": DOC + "make_convent_DISTINGUISHEDGENTLEMAN.html",
    "partial": DOC + "make_convent_PARTIAL.html",
    "addvariant": ("https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino."
                   "utilities/topic/a/addvariant.html"),
}


@dataclass
class Fix:
    """A safe, mechanical edit.  ``apply`` never runs on an unparsed file."""

    path: Path
    action: str                  # insert | append | replace
    description: str
    line: int = 0                # 1-based anchor for insert/replace
    end_line: int = 0
    text: str = ""

    def to_dict(self) -> Dict[str, object]:
        return {
            "path": str(self.path),
            "action": self.action,
            "description": self.description,
            "line": self.line,
            "end_line": self.end_line,
            "text": self.text,
        }


@dataclass
class Diagnostic:
    rule_id: str
    severity: str
    title: str
    message: str
    path: Optional[Path] = None
    line: int = 0
    hint: str = ""
    doc: str = ""
    fix: Optional[Fix] = None
    project: str = ""
    module: str = ""

    def sort_key(self) -> Tuple[str, int, str]:
        return (str(self.path or ""), self.line, self.rule_id)

    def to_dict(self) -> Dict[str, object]:
        return {
            "rule": self.rule_id,
            "severity": self.severity,
            "title": self.title,
            "message": self.message,
            "file": str(self.path) if self.path else None,
            "line": self.line,
            "hint": self.hint,
            "doc": self.doc,
            "project": self.project,
            "module": self.module,
            "fix": self.fix.to_dict() if self.fix else None,
        }


@dataclass
class Rule:
    id: str
    title: str
    severity: str
    summary: str
    doc: str
    tags: Tuple[str, ...]
    fixable: bool
    check: Callable[["RuleContext"], Iterable[Diagnostic]]


@dataclass
class RuleContext:
    tree: Tree
    root: Path
    #: rules whose findings can be suppressed by id
    enabled: Optional[set] = None


RULES: List[Rule] = []


def rule(id: str, title: str, severity: str, summary: str, doc: str,
         tags: Sequence[str] = (), fixable: bool = False):
    def wrap(fn):
        RULES.append(Rule(id, title, severity, summary, doc, tuple(tags),
                          fixable, fn))
        return fn
    return wrap


def _diag(rule_id: str, module: Optional[Module] = None, path: Optional[Path] = None,
          line: int = 0, message: str = "", hint: str = "",
          fix: Optional[Fix] = None, severity: Optional[str] = None) -> Diagnostic:
    meta = RULE_BY_ID[rule_id]
    return Diagnostic(
        rule_id=rule_id,
        severity=severity or meta.severity,
        title=meta.title,
        message=message,
        path=path or (module.makefile_path if module else None),
        line=line,
        hint=hint,
        doc=meta.doc,
        fix=fix,
        project=module.project.rel if module else "",
        module=module.rel if module else "",
    )


# ---------------------------------------------------------------------------
# Structure
# ---------------------------------------------------------------------------


@rule("QBD101", "common.mk never includes qtargets.mk", "error",
      "Without `include $(MKFILES_ROOT)/qtargets.mk` the project has no link "
      "or install rules, so `make` succeeds without producing anything.",
      DOCS["qtargets.mk"], tags=("structure",), fixable=True)
def check_qtargets(ctx: RuleContext):
    for project in ctx.tree.projects:
        common = project.common
        if common is None:
            continue
        if common.has_include("qtargets.mk"):
            continue
        fix = None
        text = _read(common.path)
        if "# Postset" not in text and "# postset" not in text:
            fix = Fix(common.path, "append",
                      "Append `include $(MKFILES_ROOT)/qtargets.mk`",
                      text="include $(MKFILES_ROOT)/qtargets.mk")
        yield _diag("QBD101", path=common.path, line=_last_line(common),
                    message=(f"{_rel(common.path, ctx.root)} defines no targets: "
                             "qtargets.mk is not included."),
                    hint=("Add `include $(MKFILES_ROOT)/qtargets.mk` as the last "
                          "line of the preset section."),
                    fix=fix)


@rule("QBD102", "common.mk is missing the QCONFIG block", "error",
      "The first four lines of common.mk load qconfig.mk, which defines the "
      "toolchain and install roots.  Without them the QNX variables that "
      "qtargets.mk relies on are undefined.",
      DOCS["qconfig.mk"], tags=("structure",), fixable=True)
def check_qconfig(ctx: RuleContext):
    for project in ctx.tree.projects:
        common = project.common
        if common is None:
            continue
        if common.has_include("qconfig.mk") or _includes_macro(common, "QCONFIG"):
            continue
        fix = Fix(common.path, "insert",
                  "Prepend the QCONFIG block",
                  line=1,
                  text=("ifndef QCONFIG\n"
                        "QCONFIG=qconfig.mk\n"
                        "endif\n"
                        "include $(QCONFIG)\n"
                        "\n"))
        yield _diag("QBD102", path=common.path, line=1,
                    message=(f"{_rel(common.path, ctx.root)} does not load "
                             "qconfig.mk (QCONFIG)."),
                    hint=("QNX documents these four lines as the start of every "
                          "common.mk: ifndef QCONFIG / QCONFIG=qconfig.mk / "
                          "endif / include $(QCONFIG)."),
                    fix=fix)


@rule("QBD103", "bottom-level Makefile recurses instead of including common.mk",
      "error",
      "A directory with no subdirectories is the variant level; it must "
      "include the project's common.mk.  Recursing there builds nothing.",
      DOCS["conventions"], tags=("structure",))
def check_bottom_recurse(ctx: RuleContext):
    project_roots = {p.root for p in ctx.tree.projects}
    for directory, ev in ctx.tree.recurse_dirs:
        if any(directory.is_relative_to(root) and directory != root
               for root in project_roots):
            has_child_makefile = any(
                child.is_dir() and any((child / n).is_file()
                                       for n in ("Makefile", "makefile"))
                for child in _children(directory))
            if not has_child_makefile:
                yield _diag("QBD103", path=ev.path,
                            line=ev.include_line("recurse.mk") or 0,
                            message=(f"{_rel(ev.path, ctx.root)} includes "
                                     "recurse.mk but has no subdirectories, so "
                                     "nothing is built here."),
                            hint=("The variant-level Makefile should include the "
                                  "project's common.mk (e.g. `include ../../common.mk`)."))


@rule("QBD104", "common.mk exists but no variant directory builds it", "warning",
      "A common.mk with no variant directory below it is never reached by "
      "make, so the project silently builds nothing.",
      DOCS["conventions"], tags=("structure",))
def check_no_variants(ctx: RuleContext):
    for project in ctx.tree.projects:
        if project.modules:
            continue
        common = project.common
        line = _last_line(common) if common else 0
        yield _diag("QBD104", path=common.path if common else project.root,
                    line=line,
                    message=(f"{project.rel}/common.mk has no variant directory "
                             "(nto/<cpu>/<variant>)."),
                    hint=("Create one with `addvariant nto aarch64le o.le` or "
                          "`qnxbd init`; otherwise `make` has nothing to recurse into."))


@rule("QBD105", "recursive Makefile has no LIST tag", "info",
      "LIST names the directory level so partial builds (OSLIST, CPULIST, "
      "VARIANTLIST) and addvariant can find it.  A tree without LIST still "
      "builds everything with a plain `make`.",
      DOCS["partial"], tags=("structure",))

def check_list_tag(ctx: RuleContext):
    for directory, ev in ctx.tree.recurse_dirs:
        if not any(child.is_dir() for child in _children(directory)):
            continue
        if ev.has_include("recurse.mk") is False:
            continue
        declared = _var_assigned(ev, "LIST")
        if declared is None:
            yield _diag("QBD105", path=ev.path,
                        line=ev.include_line("recurse.mk") or 1,
                        message=(f"{_rel(ev.path, ctx.root)} recurses but does "
                                 "not tag its level with LIST=."),
                        hint=("Optional: `LIST=OS`, `LIST=CPU` or `LIST=VARIANT` "
                              "enables `make CPULIST=...` partial builds and lets "
                              "addvariant find the level."))


@rule("QBD106", "include of common.mk does not resolve", "error",
      "The variant Makefile points at a common.mk that is not there; the "
      "build stops with 'No such file or directory'.",
      DOCS["conventions"], tags=("structure",))
def check_missing_common(ctx: RuleContext):
    for directory, ev in list(ctx.tree.recurse_dirs) + list(ctx.tree.plain_makefiles):
        for rec in ev.missing_includes:
            if rec.expr.find("common.mk") >= 0:
                yield _diag("QBD106", path=ev.path, line=rec.line,
                            message=(f"`{rec.expr}` resolves to "
                                     f"'{rec.expanded or '(empty)'}' which does "
                                     "not exist."),
                            hint="Fix the relative path to the project's common.mk.")


@rule("QBD108", "local include target is missing", "error",
      "An include that is not a QNX framework file (qconfig.mk, recurse.mk, "
      "qtargets.mk) must exist on disk before make can read it.",
      DOCS["conventions"], tags=("structure",))
def check_missing_include(ctx: RuleContext):
    framework = ("qtargets.mk", "recurse.mk", "qconfig.mk", "qrules.mk",
                 "qcommon.mk", "qfuncs.mk", "qmacros.mk")
    seen = set()
    for ev in ([ev for _, ev in ctx.tree.recurse_dirs]
               + [m.makefile for m in ctx.tree.modules]
               + [p.common for p in ctx.tree.projects if p.common is not None]):
        for rec in ev.missing_includes:
            base = rec.expanded.rsplit("/", 1)[-1]
            if base in framework or not rec.expanded:
                continue
            key = (str(ev.path), rec.line)
            if key in seen:
                continue
            seen.add(key)
            yield _diag("QBD108", path=ev.path, line=rec.line,
                        message=(f"included file '{rec.expanded}' does not exist."),
                        hint="Correct the path or create the file.")


# ---------------------------------------------------------------------------
# Module configuration
# ---------------------------------------------------------------------------


@rule("QBD109", "recursion gap: a directory on the path has no Makefile",
      "error",
      "recurse.mk only descends into directories that contain a Makefile, so a "
      "missing one in the middle of nto/<cpu>/<variant> hides every variant "
      "below it from a top-level make.",
      DOCS["conventions"], tags=("structure",))
def check_recursion_gap(ctx: RuleContext):
    for module in ctx.tree.modules:
        try:
            parts = module.dir.relative_to(module.project.root).parts
        except ValueError:
            continue
        node = module.project.root
        for index, part in enumerate(parts):
            node = node / part
            if node == module.dir:
                break
            if any((node / name).is_file()
                   for name in ("Makefile", "makefile", "GNUmakefile")):
                continue
            yield _diag("QBD109", module=module,
                        message=(f"{_rel(node, ctx.root)} has no Makefile, so "
                                 f"recurse.mk never reaches {module.rel}."),
                        hint=("Add a recursing Makefile at every level (LIST=OS at "
                              "the top, LIST=CPU under it, LIST=VARIANT below)."))
            break


@rule("QBD201", "LIBS entries carry a linker -l prefix", "error",
      "In the QNX makefile system LIBS is a list of library stems; the rules "
      "add -l themselves, so `-lscreen` becomes `-l-lscreen`.",
      DOCS["qrules.mk"], tags=("link",), fixable=True)
def check_libs_stems(ctx: RuleContext):
    for module in ctx.tree.modules:
        prefixed = [lib for lib in module.libs if lib.startswith("-l")]
        if not prefixed:
            continue
        fix = _strip_l_prefix(module)
        path, line = _common_point(module, "LIBS")
        yield _diag("QBD201", module=module, path=path, line=line,
                    message=(f"LIBS contains {', '.join(prefixed)}; QNX expects "
                             "stems such as `screen`."),
                    hint="Write `LIBS+=screen` instead of `LIBS+=-lscreen`.",
                    fix=fix)


@rule("QBD202", "module has no NAME", "error",
      "NAME defaults to the project directory name; when even that is empty "
      "the link step has no output name.",
      DOCS["qrules.mk"], tags=("module",))
def check_name(ctx: RuleContext):
    for module in ctx.tree.modules:
        if module.name.strip():
            continue
        yield _diag("QBD202", module=module,
                    message="NAME is empty for this variant.",
                    hint="Set `NAME=<image name>` in common.mk.")


@rule("QBD203", "INSTALLDIR starts with a slash", "warning",
      "INSTALLDIR is relative to the install root ($QNX_TARGET or "
      "INSTALL_ROOT_nto); a leading slash installs outside the staging tree.",
      DOCS["qtargets.mk"], tags=("install",))
def check_installdir_slash(ctx: RuleContext):
    for module in ctx.tree.modules:
        if module.install_dir.startswith("/") and module.install_dir != "/dev/null":
            path, line = _common_point(module, "INSTALLDIR")
            yield _diag("QBD203", module=module, path=path, line=line,
                        message=f"INSTALLDIR={module.install_dir} is absolute.",
                        hint="Drop the leading slash (e.g. `usr/bin`).")


@rule("QBD204", "INSTALLDIR is not a standard destination", "info",
      "Binaries belong in bin/usr/bin/sbin/usr/sbin, libraries in lib or "
      "lib/dll; a non-standard path is legal but usually a typo.",
      DOCS["qtargets.mk"], tags=("install",))
def check_installdir_standard(ctx: RuleContext):
    for module in ctx.tree.modules:
        if not module.install_dir_explicit:
            continue
        directory = module.install_dir.lstrip("/")
        if directory in ("/dev/null", "dev/null"):
            continue
        allowed = STANDARD_INSTALL_DIRS["library" if module.is_library else "exe"]
        if directory not in allowed and not directory.startswith(("usr/lib/", "usr/include/")):
            path, line = _common_point(module, "INSTALLDIR")
            yield _diag("QBD204", module=module, path=path, line=line,
                        message=f"INSTALLDIR={module.install_dir} is unusual for "
                                f"a {module.kind} module.",
                        hint="Check the install root layout.")


@rule("QBD205", "executable has no usage file", "warning",
      "qtargets.mk embeds the usage message from USEFILE (default "
      "<project>/<NAME>.use).  A missing file leaves `use <cmd>` empty and "
      "breaks installs of the .use file.",
      DOCS["qtargets.mk"], tags=("module",))
def check_usefile(ctx: RuleContext):
    for module in ctx.tree.modules:
        if module.kind != "exe" or module.usefile is None:
            continue
        if module.usefile_path is not None:
            continue
        expected = module.usefile_expected or Path(f"{module.name}.use")
        path, line = _common_point(module, "USEFILE")
        if not line:
            path, line = _common_point(module, "NAME")
        yield _diag("QBD205", module=module, path=path, line=line,
                    message=(f"USEFILE '{expected}' does not exist next to "
                             f"{module.project.name}/."),
                    hint=("Generate it (`./" + module.name + " --help 2> "
                          + module.name + ".use`) or set `USEFILE=` explicitly."))


@rule("QBD206", "PINFO block has no DESCRIPTION", "info",
      "PINFO feeds the .pinfo file that `use -i` reads; DESCRIPTION is the "
      "field users see.",
      DOCS["qtargets.mk"], tags=("module",))
def check_pinfo(ctx: RuleContext):
    for project in ctx.tree.projects:
        common = project.common
        if common is None or not common.include_line("qtargets.mk"):
            pass
        text = _read(common.path) if common else ""
        if "define PINFO" not in text:
            continue
        if "PINFO DESCRIPTION" in text:
            continue
        line = _find_line(text, "define PINFO")
        yield _diag("QBD206", path=common.path if common else None, line=line,
                    message="PINFO is defined without a DESCRIPTION line.",
                    hint="Add `PINFO DESCRIPTION=<one line>` inside the define block.")


@rule("QBD207", "C++ sources configured through CCFLAGS only", "warning",
      "In QNX SDP 8 CCFLAGS reaches qcc but not q++; C++ flags must be set in "
      "the CXX equivalents.",
      DOCS["qrules.mk"], tags=("module",))
def check_cxxflags(ctx: RuleContext):
    for module in ctx.tree.modules:
        if not module.has_cxx_sources:
            continue
        if module.cxxflags is None and (module.ccflags or "").strip():
            path, line = _common_point(module, "CCFLAGS")
            yield _diag("QBD207", module=module, path=path, line=line,
                        message=(f"{module.rel} compiles C++ sources but sets only "
                                 "CCFLAGS."),
                        hint="Mirror the flags into CXXFLAGS for SDP 8.")


@rule("QBD208", "EXTRA_SRCVPATH entry does not exist", "error",
      "The build searches EXTRA_SRCVPATH for sources; a stale path either "
      "fails the build or silently produces an empty image.",
      DOCS["qrules.mk"], tags=("module",))
def check_extra_srcvpath(ctx: RuleContext):
    for module in ctx.tree.modules:
        for issue in module.missing_sources:
            if issue.token.endswith((".c", ".cc", ".cpp", ".s", ".S")):
                continue
            yield _diag("QBD208", module=module,
                        path=_common_point(module, "EXTRA_SRCVPATH")[0],
                        line=_common_point(module, "EXTRA_SRCVPATH")[1],
                        message=f"EXTRA_SRCVPATH '{issue.token}' is not a directory.")


@rule("QBD209", "SRCS names a file that does not exist", "error",
      "SRCS is explicit here, so a missing file is a hard error at compile "
      "time rather than a silent empty build.",
      DOCS["qrules.mk"], tags=("module",))
def check_srcs(ctx: RuleContext):
    for module in ctx.tree.modules:
        if not module.srcs_declared:
            continue
        for issue in module.missing_sources:
            if not issue.token.endswith((".c", ".cc", ".cpp", ".s", ".S")):
                continue
            yield _diag("QBD209", module=module,
                        path=_common_point(module, "SRCS")[0],
                        line=_common_point(module, "SRCS")[1],
                        message=f"SRCS entries missing: {issue.token}")


@rule("QBD210", "EXCLUDE_OBJS entries match no source", "info",
      "EXCLUDE_OBJS keeps objects from the bzip2-style 'share one source "
      "directory' pattern; stale names exclude nothing.",
      DOCS["qrules.mk"], tags=("module",))
def check_exclude_objs(ctx: RuleContext):
    for module in ctx.tree.modules:
        if not module.excluded_objs:
            continue
        stems = {f"{s.stem}.o" for s in module.sources}
        stale = [o for o in module.excluded_objs if o not in stems]
        if stale and stems:
            yield _diag("QBD210", module=module,
                        path=_common_point(module, "EXCLUDE_OBJS")[0],
                        line=_common_point(module, "EXCLUDE_OBJS")[1],
                        message=f"EXCLUDE_OBJS names no built object: {', '.join(stale)}")


# ---------------------------------------------------------------------------
# Variants and install
# ---------------------------------------------------------------------------


@rule("QBD301", "shared object relies on the default SO_VERSION", "info",
      "qtargets.mk gives a shared object the internal name lib<NAME>.so.1 by "
      "default; SDP 8 documents SO_VERSION as mandatory for that name, so a "
      "versioned library should set it explicitly.",
      DOCS["qtargets.mk"], tags=("variant",), fixable=True)
def check_so_version(ctx: RuleContext):
    for module in ctx.tree.modules:
        if module.kind != "shared" or module.so_version:
            continue
        common = module.common_path
        fix = None
        if common is not None and "# Postset" not in _read(common):
            text = _read(common)
            anchor = _find_line(text, "NAME=") or _find_line(text, "qtargets.mk")
            fix = Fix(common, "insert", "Add SO_VERSION=1 after NAME",
                      line=max(1, anchor + 1), text="SO_VERSION=1\n")
        yield _diag("QBD301", module=module,
                    path=_common_point(module, "NAME")[0],
                    line=_common_point(module, "NAME")[1],
                    message=(f"{module.name} is built as a shared object without "
                             "an explicit SO_VERSION (default 1)."),
                    hint="Set `SO_VERSION=<n>` in common.mk.",
                    fix=fix)


@rule("QBD302", "variant directory name is not a valid variant", "error",
      "Variant names are letters, digits and underscores joined by '.', '-' or "
      "'/'; anything else is not recognised by the common makefiles.",
      DOCS["variants"], tags=("variant",))
def check_variant_names(ctx: RuleContext):
    for module in ctx.tree.modules:
        variant = module.variant
        if variant is None or not variant.variant:
            continue
        for token in variant.tokens:
            if not re.fullmatch(r"[A-Za-z0-9_]+", token):
                yield _diag("QBD302", module=module,
                            message=f"variant segment '{token}' contains invalid characters.")
                break


@rule("QBD303", "variant path cannot be interpreted", "warning",
      "qnxbd could not derive OS/CPU/variant from the path; the layout is "
      "either squashed in an unsupported way or missing a level.",
      DOCS["conventions"], tags=("variant",))
def check_variant_ambiguous(ctx: RuleContext):
    for module in ctx.tree.modules:
        if module.variant is not None and not module.variant.ambiguous:
            continue
        yield _diag("QBD303", module=module,
                    message=(f"cannot infer OS/CPU/variant from '{module.rel}'."),
                    hint=("Use <project>/nto/<cpu>/<variant> or a squashed "
                          "nto-<cpu>-<variant> directory."))


@rule("QBD304", "the same variant is built in two directories", "warning",
      "Two variant directories that map to the same OS/CPU/variant write the "
      "same output and install over each other.",
      DOCS["variants"], tags=("variant",))
def check_duplicate_variant(ctx: RuleContext):
    seen: Dict[Tuple[str, str], Module] = {}
    for module in ctx.tree.modules:
        if module.variant is None:
            continue
        key = (module.project.rel, module.variant.key)
        first = seen.get(key)
        if first is None:
            seen[key] = module
            continue
        yield _diag("QBD304", module=module,
                    message=(f"{module.rel} duplicates variant "
                             f"{module.variant.key} already built by {first.rel}."))


@rule("QBD305", "two modules install the same file for one variant", "error",
      "The install step copies <INSTALLDIR>/<NAME>; a collision silently "
      "overwrites one module with the other.",
      DOCS["qtargets.mk"], tags=("install",))
def check_install_collision(ctx: RuleContext):
    seen: Dict[Tuple[str, str, str], Module] = {}
    for module in ctx.tree.modules:
        if module.variant is None or module.install_dir in ("/dev/null", "dev/null"):
            continue
        key = (module.variant.key, module.install_dir.strip("/"), module.installed_name())
        first = seen.get(key)
        if first is None:
            seen[key] = module
            continue
        if first.project.rel == module.project.rel:
            continue
        yield _diag("QBD305", module=module,
                    message=(f"{module.rel} installs {module.install_dir}/"
                             f"{module.installed_name()} which {first.rel} "
                             "already provides."))


@rule("QBD306", "module installs into the wrong class of directory", "warning",
      "Binaries and libraries have different default destinations; mixing "
      "them leaves an unbootable image or an unlinkable library.",
      DOCS["qtargets.mk"], tags=("install",))
def check_install_kind(ctx: RuleContext):
    for module in ctx.tree.modules:
        directory = module.install_dir.strip("/")
        if directory in ("dev/null", ""):
            continue
        is_bin_dir = directory in STANDARD_INSTALL_DIRS["exe"]
        is_lib_dir = directory in STANDARD_INSTALL_DIRS["library"]
        if module.is_library and is_bin_dir:
            path, line = _common_point(module, "INSTALLDIR")
            yield _diag("QBD306", module=module, path=path, line=line,
                        message=f"{module.kind} module installs into {directory}/.")
        elif not module.is_library and is_lib_dir:
            path, line = _common_point(module, "INSTALLDIR")
            yield _diag("QBD306", module=module, path=path, line=line,
                        message=f"executable installs into {directory}/.")


@rule("QBD307", "endian variant on a fixed-endian CPU", "warning",
      "x86/x86_64 have no bi-endian mode; an le/be variant suffix makes qcc "
      "look for a processor name that the toolchain does not ship.",
      DOCS["variants"], tags=("variant",))
def check_endian_cpu(ctx: RuleContext):
    for module in ctx.tree.modules:
        variant = module.variant
        if variant is None or variant.cpu not in FIXED_ENDIAN_CPUS:
            continue
        if variant.endianness:
            yield _diag("QBD307", module=module,
                        message=(f"{variant.cpu} variant '{variant.variant}' "
                                 "carries an endian suffix."),
                        hint="Drop le/be for x86 targets (use `o`, `so`, `a`).")


@rule("QBD308", "variant classes differ between CPUs", "info",
      "A project that ships a shared and a static library for one CPU usually "
      "ships both for the others; a gap shows up later as a link failure.",
      DOCS["conventions"], tags=("variant",))
def check_variant_coverage(ctx: RuleContext):
    for project in ctx.tree.projects:
        kinds: Dict[str, Dict[str, Module]] = {}
        for module in project.modules:
            if module.variant is None:
                continue
            kinds.setdefault(module.variant.cpu, {})[module.kind] = module
        if len(kinds) < 2:
            continue
        all_kinds = set().union(*[set(v) for v in kinds.values()])
        for cpu, have in sorted(kinds.items()):
            missing = all_kinds - set(have)
            if not missing:
                continue
            sample = next(iter(have.values()))
            yield _diag("QBD308", module=sample,
                        message=(f"{project.rel}: {cpu} builds {', '.join(sorted(have))} "
                                 f"but not {', '.join(sorted(missing))}."),
                        severity="info")


# ---------------------------------------------------------------------------
# Linking across projects
# ---------------------------------------------------------------------------


@rule("QBD401", "library dependency cycle between projects", "error",
      "Two projects that each link the other can never build in one pass.",
      DOCS["conventions"], tags=("link",))
def check_cycles(ctx: RuleContext):
    graph: Dict[str, set] = {}
    sample: Dict[str, Module] = {}
    for consumer, producer, stem in lib_edges(ctx.tree):
        if consumer.project.rel == producer.project.rel:
            continue
        if not compatible(consumer, producer):
            continue
        graph.setdefault(consumer.project.rel, set()).add(producer.project.rel)
        sample.setdefault(consumer.project.rel, consumer)
    for cycle in _find_cycles(graph):
        module = sample.get(cycle[0])
        yield _diag("QBD401", module=module,
                    message=" -> ".join(cycle + [cycle[0]]) + " forms a link cycle.")


@rule("QBD402", "library is recursed after the module that links it", "warning",
      "recurse.mk builds subdirectories in sorted order (EARLY_DIRS first, "
      "LATE_DIRS last).  Linking a library that a later directory builds "
      "fails on a clean tree unless the library is already staged.",
      DOCS["partial"], tags=("link",))
def check_link_order(ctx: RuleContext):
    groups: Dict[Tuple[str, str], Dict[str, object]] = {}
    for consumer, producer, stem in lib_edges(ctx.tree):
        if consumer.project.rel == producer.project.rel:
            continue
        if not compatible(consumer, producer):
            continue
        if consumer.order >= 10 ** 6 or producer.order >= 10 ** 6:
            continue
        if producer.order <= consumer.order:
            continue
        key = (consumer.rel, stem)
        group = groups.setdefault(key, {"consumer": consumer, "producers": []})
        group["producers"].append(producer)          # type: ignore[union-attr]
    for (_, stem), group in sorted(groups.items()):
        consumer = group["consumer"]                 # type: ignore[assignment]
        first = min(group["producers"], key=lambda p: p.order)  # type: ignore[union-attr]
        yield _diag("QBD402", module=consumer,
                    message=(f"{consumer.rel} links '{stem}', but {first.rel} is "
                             "recursed later in the same make run."),
                    hint=("Add the library's directory to EARLY_DIRS in the parent "
                          "Makefile, or build and stage the library first."))


@rule("QBD403", "in-tree library exists but not for this target", "error",
      "The library stem matches a module in the tree, but that module is not "
      "built for this CPU, so the linker cannot resolve it.",
      DOCS["conventions"], tags=("link",))
def check_lib_variant(ctx: RuleContext):
    groups: Dict[Tuple[str, str], Dict[str, object]] = {}
    for consumer, producer, stem in lib_edges(ctx.tree):
        key = (consumer.rel, stem)
        group = groups.setdefault(key, {"consumer": consumer, "producers": []})
        group["producers"].append(producer)          # type: ignore[union-attr]
        if compatible(consumer, producer):
            group["compatible"] = True
    for (_, stem), group in sorted(groups.items()):
        if group.get("compatible"):
            continue
        consumer = group["consumer"]                 # type: ignore[assignment]
        cpus = sorted({p.variant.cpu for p in group["producers"]        # type: ignore[union-attr]
                       if p.variant is not None})
        where = []
        for producer in group["producers"]:          # type: ignore[union-attr]
            where.append(producer.rel)
        yield _diag("QBD403", module=consumer,
                    message=(f"{consumer.rel} links '{stem}', but this tree builds "
                             f"it only for {', '.join(cpus) or 'no cpu'} "
                             f"({', '.join(sorted(where))})."))


@rule("QBD404", "library stem is produced by more than one module", "warning",
      "With two in-tree producers the link picks whichever directory the "
      "toolchain searches first, which is rarely what the author meant.",
      DOCS["qrules.mk"], tags=("link",))
def check_ambiguous_lib(ctx: RuleContext):
    by_stem: Dict[str, List[Module]] = {}
    for module in ctx.tree.modules:
        if module.is_library:
            by_stem.setdefault(module.name, []).append(module)
    for stem, modules in by_stem.items():
        projects = {m.project.rel for m in modules}
        if len(projects) < 2:
            continue
        for consumer, producer, edge_stem in lib_edges(ctx.tree):
            if edge_stem != stem:
                continue
            yield _diag("QBD404", module=consumer,
                        message=(f"'{stem}' is provided by {', '.join(sorted(projects))}; "
                                 "the link is ambiguous."))
            break


@rule("QBD405", "LIBPREF/LIBPOST names a library that is never linked", "warning",
      "LIBPREF_<stem>/LIBPOST_<stem> only apply to a stem listed in LIBS; a "
      "typo silently drops the static-link options.",
      DOCS["qrules.mk"], tags=("link",))
def check_libpref(ctx: RuleContext):
    for module in ctx.tree.modules:
        for kind, table in (("LIBPREF", module.libpref), ("LIBPOST", module.libpost)):
            for stem in table:
                if stem not in module.libs:
                    yield _diag("QBD405", module=module,
                                path=_common_point(module, f"{kind}_{stem}")[0],
                                line=_common_point(module, f"{kind}_{stem}")[1],
                                message=(f"{kind}_{stem} has no matching entry in "
                                         f"LIBS ({' '.join(module.libs) or 'empty'})."))


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _read(path: Optional[Path]) -> str:
    if path is None:
        return ""
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def _rel(path: Optional[Path], root: Path) -> str:
    if path is None:
        return ""
    try:
        return str(path.relative_to(root)) or "."
    except ValueError:
        return str(path)


def _common_point(module: Module, name: str) -> Tuple[Optional[Path], int]:
    """Where in common.mk a value was set (falls back to the Makefile)."""
    if module.common is not None:
        return module.common.path, _var_line(module.common, name)
    return module.makefile_path, 0


def _has_recursion_gap(module: Module) -> bool:
    try:
        parts = module.dir.relative_to(module.project.root).parts
    except ValueError:
        return False
    node = module.project.root
    for part in parts:
        node = node / part
        if node == module.dir:
            break
        if any((node / name).is_file()
               for name in ("Makefile", "makefile", "GNUmakefile")):
            continue
        return True
    return False


def _last_line(ev) -> int:
    return len(ev.statements) and max(getattr(s, "line", 0) for s in ev.statements) or 0


def _find_line(text: str, needle: str) -> int:
    for no, line in enumerate(text.splitlines(), start=1):
        if needle in line:
            return no
    return 0


def _includes_macro(ev, name: str) -> bool:
    return any(rec.expr.find(name) >= 0 for rec in ev.includes)


def _var_assigned(ev, name: str) -> Optional[str]:
    for stmt in ev.statements:
        if getattr(stmt, "name", None) == name:
            return getattr(stmt, "value", "")
    return None


def _var_value(ev, name: str) -> str:
    value = _var_assigned(ev, name)
    return "" if value is None else value.strip()


def _var_line(ev, name: str) -> int:
    for stmt in ev.statements:
        if getattr(stmt, "name", None) == name:
            return getattr(stmt, "line", 0)
    return 0


def _common_line(module: Module, name: str) -> int:
    if module.common is None:
        return 0
    line = _var_line(module.common, name)
    return line


def _children(directory: Path) -> List[Path]:
    try:
        return sorted(p for p in directory.iterdir() if p.is_dir())
    except OSError:
        return []


def _strip_l_prefix(module: Module) -> Optional[Fix]:
    common = module.common_path
    makefile = module.makefile_path
    for path in (common, makefile):
        if path is None or not path.is_file():
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        lines = text.splitlines()
        changed = False
        for idx, line in enumerate(lines, start=1):
            if re.match(r"^\s*LIBS\s*(\+=|=|:=)", line):
                new_line = re.sub(r"(?<![A-Za-z0-9_./-])-l([A-Za-z0-9_.+-]+)",
                                  r"\1", line.split("#", 1)[0])
                if line.split("#", 1)[0] != new_line:
                    lines[idx - 1] = new_line + ("#" + line.split("#", 1)[1] if "#" in line else "")
                    changed = True
        if changed:
            return Fix(path, "replace", "Remove -l prefixes from LIBS",
                       line=1, end_line=len(text.splitlines()), text="\n".join(lines) + "\n")
    return None


def _find_cycles(graph: Dict[str, set]) -> List[List[str]]:
    """Return each elementary cycle once, in a deterministic order."""
    cycles: List[List[str]] = []
    seen: set = set()

    def walk(node: str, path: List[str], visiting: set) -> None:
        for nxt in sorted(graph.get(node, ())):
            if nxt in visiting:
                start = path.index(nxt)
                cycle = path[start:]
                key = tuple(sorted(cycle))
                if key not in seen:
                    seen.add(key)
                    cycles.append(cycle)
                continue
            if len(path) > 12:
                continue
            walk(nxt, path + [nxt], visiting | {nxt})

    for node in sorted(graph):
        walk(node, [node], {node})
    return cycles


RULE_BY_ID: Dict[str, Rule] = {r.id: r for r in RULES}


def run_rules(tree: Tree, root: Path, only: Optional[Sequence[str]] = None,
              skip: Optional[Sequence[str]] = None) -> List[Diagnostic]:
    ctx = RuleContext(tree=tree, root=root)
    diagnostics: List[Diagnostic] = []
    only_set = set(only) if only else None
    skip_set = set(skip or ())
    for rule_obj in RULES:
        if only_set is not None and rule_obj.id not in only_set:
            continue
        if rule_obj.id in skip_set:
            continue
        for diagnostic in rule_obj.check(ctx):
            diagnostics.append(diagnostic)
    # A value in common.mk is shared by every variant of the project, so the
    # same finding would otherwise appear once per CPU.
    unique: List[Diagnostic] = []
    seen = set()
    for diagnostic in diagnostics:
        key = (diagnostic.rule_id, str(diagnostic.path), diagnostic.line,
               diagnostic.message)
        if key in seen:
            continue
        seen.add(key)
        unique.append(diagnostic)
    unique.sort(key=lambda d: d.sort_key())
    return unique
