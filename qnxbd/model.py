"""The build-tree model: QNX recursive Makefile layout, projects, variants.

The QNX SDP convention is a directory tree where every level has a Makefile:
the top levels recurse (``recurse.mk``), and the bottom level includes the
project's ``common.mk``, which pulls in ``qtargets.mk``.  The level a
directory sits at is encoded in its path, read from the bottom up:

    .../<SECTION>/<OS>/<CPU>/<VARIANT>

``common.mk`` then derives VARIANT1, CPU, OS, SECTION and PROJECT from that
path.  This module rebuilds the same picture without a QNX installation, so a
host-side tool can reason about what *would* be built for which target.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Set, Tuple

from .makefile import (
    EvaluatedFile,
    VarTable,
    evaluate_file,
    is_makefile,
)

#: QNX OS level names that may appear in a variant path.
KNOWN_OS = ("nto",)

#: CPU names whose endianness cannot be selected with a variant suffix.
FIXED_ENDIAN_CPUS = ("x86_64", "x86")

#: Standard install destinations, by module kind.
STANDARD_INSTALL_DIRS = {
    "exe": {"bin", "usr/bin", "sbin", "usr/sbin", "usr/local/bin"},
    "library": {"lib", "lib/dll", "usr/lib", "usr/lib/dll", "usr/lib/gcc"},
}

_SKIP_DIRS = {".git", ".hg", ".svn", "node_modules", "__pycache__", "build"}

_OS_TOKEN_RE = re.compile(r"^(nto|nto[0-9.]*|linux|qnx)$")


@dataclass
class Variant:
    """One build variant: the OS/CPU/variant triple of a variant directory."""

    os: str
    cpu: str
    variant: str
    raw_components: Tuple[str, ...] = ()
    ambiguous: bool = False

    @property
    def tokens(self) -> Tuple[str, ...]:
        return tuple(t for t in re.split(r"[.\-/]", self.variant) if t)

    @property
    def kind(self) -> str:
        """'static', 'shared', 'shared-objects' or 'exe'.

        QNX decides by distinguished variant names: ``a`` builds an object
        library, ``so``/``dll`` a shared object, ``shared`` compiles for a
        shared object without linking one.  Without any of those, the
        variant produces an executable.
        """
        toks = set(self.tokens)
        if "a" in toks:
            return "static"
        if "so" in toks or "dll" in toks:
            return "shared"
        if "shared" in toks:
            return "shared-objects"
        return "exe"

    @property
    def is_library(self) -> bool:
        return self.kind != "exe"

    @property
    def endianness(self) -> Optional[str]:
        toks = [t for t in self.tokens if t in ("le", "be")]
        return toks[-1] if toks else None

    @property
    def is_debug(self) -> bool:
        return "g" in self.tokens

    @property
    def key(self) -> str:
        return f"{self.os}/{self.cpu}/{self.variant}"

    def __str__(self) -> str:  # pragma: no cover - display helper
        return self.key


@dataclass
class ProjectUnit:
    """A project: the directory that owns a ``common.mk``."""

    root: Path
    rel: str
    name: str
    common: Optional[EvaluatedFile]
    modules: List["Module"] = field(default_factory=list)

    @property
    def common_path(self) -> Optional[Path]:
        return None if self.common is None else self.common.path


@dataclass
class SourceIssue:
    token: str
    resolved: Optional[Path]


@dataclass
class Module:
    """A variant directory: the place where one thing actually gets built."""

    dir: Path
    rel: str
    project: ProjectUnit
    variant: Optional[Variant]
    makefile: EvaluatedFile
    common: Optional[EvaluatedFile]
    vars: VarTable
    order: int = 0

    name: str = ""
    install_dir: str = ""
    install_dir_explicit: bool = False
    usefile: Optional[str] = None
    usefile_explicit: bool = False
    libs: List[str] = field(default_factory=list)
    libpref: Dict[str, str] = field(default_factory=dict)
    libpost: Dict[str, str] = field(default_factory=dict)
    so_version: Optional[str] = None
    pinfo: Optional[str] = None
    links: List[str] = field(default_factory=list)
    cxxflags: Optional[str] = None
    ccflags: Optional[str] = None
    srcs_declared: bool = False
    sources: List[Path] = field(default_factory=list)
    missing_sources: List[SourceIssue] = field(default_factory=list)
    excluded_objs: List[str] = field(default_factory=list)
    has_cxx_sources: bool = False

    @property
    def kind(self) -> str:
        return "exe" if self.variant is None else self.variant.kind

    @property
    def is_library(self) -> bool:
        return self.kind != "exe"

    @property
    def makefile_path(self) -> Path:
        return self.makefile.path

    @property
    def common_path(self) -> Optional[Path]:
        return None if self.common is None else self.common.path

    @property
    def usefile_path(self) -> Optional[Path]:
        if self.usefile is None:
            return None
        resolved = _resolve_root_path(self.usefile, self.project.root)
        if resolved is not None and resolved.is_file():
            return resolved
        token = _strip_root_macros(self.usefile)
        if not token:
            return None
        for base in (self.dir, self.project.root):
            cand = base / token
            if cand.is_file():
                return cand
        return None

    @property
    def usefile_expected(self) -> Optional[Path]:
        """Where qtargets.mk would look for the usage file."""
        if self.usefile is None:
            return None
        resolved = _resolve_root_path(self.usefile, self.project.root)
        if resolved is not None:
            try:
                return resolved.relative_to(self.project.root)
            except ValueError:
                return resolved
        token = _strip_root_macros(self.usefile)
        return Path(token) if token else None

    def installed_name(self) -> str:
        if self.kind == "static":
            return f"lib{self.name}.a"
        if self.kind == "shared":
            return f"lib{self.name}.so"
        return self.name


@dataclass
class Tree:
    root: Path
    projects: List[ProjectUnit] = field(default_factory=list)
    modules: List[Module] = field(default_factory=list)
    recurse_dirs: List[Tuple[Path, EvaluatedFile]] = field(default_factory=list)
    plain_makefiles: List[Tuple[Path, EvaluatedFile]] = field(default_factory=list)
    skipped_dirs: List[Path] = field(default_factory=list)
    errors: List[str] = field(default_factory=list)

    def find_modules(self, name: str) -> List[Module]:
        return [m for m in self.modules if m.name == name]

    def variants(self) -> List[Variant]:
        seen: Dict[str, Variant] = {}
        for m in self.modules:
            if m.variant is not None:
                seen.setdefault(m.variant.key, m.variant)
        return list(seen.values())


_ROOT_MACROS = ("$(PROJECT_ROOT)", "$(SECTION_ROOT)", "$(PRODUCT_ROOT)",
                "${PROJECT_ROOT}", "${SECTION_ROOT}", "${PRODUCT_ROOT}")


def _strip_root_macros(value: str) -> str:
    """Turn ``$(PROJECT_ROOT)/bin/x`` into a path relative to the project."""
    value = value.strip()
    had_macro = any(macro in value for macro in _ROOT_MACROS)
    for macro in _ROOT_MACROS:
        value = value.replace(macro, "")
    value = value.strip()
    if had_macro:
        value = value.lstrip("/")
    return value


def _expand_preserving_roots(table: VarTable, name: str) -> str:
    """Expand a value but keep the QNX *_ROOT macros unresolved."""
    raw = table.literal(name)
    for index, macro in enumerate(_ROOT_MACROS):
        raw = raw.replace(macro, f"__QNXBD_ROOT_{index}__")
    expanded = table.expand(raw)
    for index, macro in enumerate(_ROOT_MACROS):
        expanded = expanded.replace(f"__QNXBD_ROOT_{index}__", macro)
    return expanded


def _resolve_root_path(value: str, project_root: Path) -> Optional[Path]:
    """Resolve a value that may start with one of the QNX *_ROOT macros."""
    value = value.strip()
    if not value:
        return None
    roots = {
        "$(PRODUCT_ROOT)": project_root.parent,
        "${PRODUCT_ROOT}": project_root.parent,
        "$(PROJECT_ROOT)": project_root,
        "${PROJECT_ROOT}": project_root,
        "$(SECTION_ROOT)": project_root.parent,
        "${SECTION_ROOT}": project_root.parent,
    }
    for macro, base in roots.items():
        if value.startswith(macro):
            rest = value[len(macro):].lstrip("/")
            return base / rest if rest else base
    path = Path(value)
    if path.is_absolute():
        return path
    return project_root / path


def _read_vars(m: Module, table: VarTable) -> None:
    name_var = table.get("NAME")
    if name_var is None:
        m.name = m.project.name
    else:
        m.name = table.raw("NAME").strip()

    install = table.raw("INSTALLDIR")
    m.install_dir_explicit = bool(install.strip())
    if m.install_dir_explicit:
        m.install_dir = install.strip()
    else:
        m.install_dir = "lib/dll" if m.kind == "shared" else ("lib" if m.kind == "static" else "bin")

    usefile_var = table.get("USEFILE")
    if usefile_var is not None:
        m.usefile_explicit = True
        value = _expand_preserving_roots(table, "USEFILE").strip()
        m.usefile = value if value else None
    elif m.kind == "exe":
        m.usefile = f"$(PROJECT_ROOT)/{m.name}.use"
    else:
        m.usefile = None

    m.libs = table.raw("LIBS").split()
    m.links = table.raw("LINKS").split()
    m.so_version = table.raw("SO_VERSION").strip() or None
    m.ccflags = table.raw("CCFLAGS")
    m.cxxflags = None if table.get("CXXFLAGS") is None else table.raw("CXXFLAGS")
    m.pinfo = table.raw("PINFO")
    m.excluded_objs = table.raw("EXCLUDE_OBJS").split()
    for key, var in table.items():
        if key.startswith("LIBPREF_"):
            m.libpref[key[len("LIBPREF_"):]] = var.value
        elif key.startswith("LIBPOST_"):
            m.libpost[key[len("LIBPOST_"):]] = var.value


def _collect_sources(m: Module, table: VarTable, root: Path) -> None:
    declared = table.get("SRCS")
    search: List[Path] = []
    for token in _expand_preserving_roots(table, "EXTRA_SRCVPATH").split():
        cand = _resolve_root_path(token, m.project.root)
        if cand is None:
            continue
        if cand.is_dir():
            search.append(cand)
        else:
            m.missing_sources.append(SourceIssue(token, None))
    # SRCVPATH defaults to the chain from the variant directory up to the
    # project root, which is where QNX expects source to live.
    d = m.dir
    while True:
        search.append(d)
        if d == m.project.root or m.project.root not in d.parents:
            break
        d = d.parent

    if declared is not None:
        m.srcs_declared = True
        value = table.raw("SRCS").strip() or _expand_preserving_roots(table, "SRCS").strip()
        for token in value.split():
            token = _strip_root_macros(token)
            if not token:
                continue
            found = None
            for base in search:
                cand = base / token
                if cand.is_file():
                    found = cand
                    break
            if found is None:
                resolved = _resolve_root_path(token, m.project.root)
                if resolved is not None and resolved.is_file():
                    found = resolved
            if found is None:
                m.missing_sources.append(SourceIssue(token, None))
            else:
                m.sources.append(found)
    else:
        exts = {".c", ".cc", ".cpp", ".s", ".S", ".cxx"}
        seen: Set[Path] = set()
        for base in search:
            try:
                entries = sorted(base.iterdir())
            except OSError:
                continue
            for entry in entries:
                if entry.is_file() and entry.suffix in exts and entry not in seen:
                    seen.add(entry)
                    m.sources.append(entry)
    m.has_cxx_sources = any(s.suffix in (".cc", ".cpp", ".cxx") for s in m.sources)


def infer_variant(project_root: Path, module_dir: Path) -> Optional[Variant]:
    try:
        parts = module_dir.relative_to(project_root).parts
    except ValueError:
        return None
    if not parts:
        return None
    parts = tuple(p for p in parts if p not in ("", "."))
    if not parts:
        return None
    if len(parts) == 1:
        comp = parts[0]
        tokens = comp.split("-")
        if len(tokens) >= 2 and _OS_TOKEN_RE.match(tokens[0]):
            if len(tokens) >= 3:
                return Variant(tokens[0], tokens[1], "-".join(tokens[2:]), parts)
            return Variant(tokens[0], tokens[1], "o", parts, ambiguous=True)
        if _OS_TOKEN_RE.match(comp):
            return Variant(comp, "", "", parts, ambiguous=True)
        return Variant("nto", comp, "o", parts, ambiguous=True)
    if len(parts) == 2:
        return Variant("nto", parts[0], parts[1], parts)
    os_name, cpu, variant = parts[-3], parts[-2], parts[-1]
    return Variant(os_name, cpu, variant, parts)


def _recurse_order(root: Path, tree: Tree) -> Dict[Path, int]:
    """Reproduce the directory order recurse.mk visits.

    Subdirectories are visited in sorted order, except that EARLY_DIRS are
    visited first and LATE_DIRS last; a directory carrying ``Makefile.dnm``
    is not visited at all.
    """
    order: Dict[Path, int] = {}
    counter = 0

    def visit(directory: Path, depth: int = 0) -> None:
        nonlocal counter
        if depth > 40:
            return
        try:
            children = sorted((p for p in directory.iterdir() if p.is_dir()),
                              key=lambda p: p.name)
        except OSError:
            return
        children = [c for c in children if c.name not in _SKIP_DIRS]
        if not children:
            return
        early: Sequence[str] = ()
        late: Sequence[str] = ()
        rec = next((ev for p, ev in tree.recurse_dirs if p == directory), None)
        if rec is not None:
            table = VarTable()
            early = _words(_evaluate_var(directory, "EARLY_DIRS", table))
            late = _words(_evaluate_var(directory, "LATE_DIRS", table))
        def rank(child: Path) -> Tuple[int, str]:
            if child.name in early:
                return (0, child.name)
            if child.name in late:
                return (2, child.name)
            return (1, child.name)
        for child in sorted(children, key=rank):
            if (child / "Makefile.dnm").exists() or (child / "makefile.dnm").exists():
                tree.skipped_dirs.append(child)
                continue
            has_makefile = any((child / n).is_file()
                               for n in ("Makefile", "makefile", "GNUmakefile"))
            if not has_makefile:
                continue
            order[child] = counter
            counter += 1
            visit(child, depth + 1)

    visit(root)
    return order


def _evaluate_var(directory: Path, name: str, table: VarTable) -> str:
    for candidate in ("Makefile", "makefile"):
        path = directory / candidate
        if path.is_file():
            evaluate_file(path, table)
            return table.raw(name)
    return ""


def _words(text: str) -> List[str]:
    return [w for w in re.split(r"\s+", text.strip()) if w]


def build_tree(root: Path) -> Tree:
    root = root.resolve()
    tree = Tree(root=root)
    makefiles: List[Path] = []
    common_files: List[Path] = []
    for directory, subdirs, files in os.walk(root):
        subdirs[:] = sorted(d for d in subdirs if d not in _SKIP_DIRS)
        for name in sorted(files):
            path = Path(directory) / name
            if is_makefile(path):
                makefiles.append(path)
            elif name == "common.mk":
                common_files.append(path)

    module_dirs: Dict[Path, Tuple[EvaluatedFile, Optional[Path]]] = {}
    for mf in makefiles:
        table = VarTable()
        ev = evaluate_file(mf, table)
        local_common: Optional[Path] = None
        for rec in ev.includes:
            if rec.resolved is not None and rec.resolved.name == "common.mk":
                local_common = rec.resolved.resolve()
                break
        if local_common is not None:
            module_dirs[mf.parent.resolve()] = (ev, local_common)
        elif ev.has_include("recurse.mk") or any(
                rec.expr.find("QRECURSE") >= 0 or rec.expr.find("recurse.mk") >= 0
                for rec in ev.includes) or _declares_level(ev, table):
            tree.recurse_dirs.append((mf.parent.resolve(), ev))
        else:
            tree.plain_makefiles.append((mf.parent.resolve(), ev))

    project_roots: Dict[Path, ProjectUnit] = {}
    for common in common_files:
        root_dir = common.parent.resolve()
        project_roots[root_dir] = ProjectUnit(
            root=root_dir,
            rel=str(root_dir.relative_to(root)) if root_dir != root else ".",
            name=root_dir.name,
            common=evaluate_file(common, VarTable()),
        )

    for directory, (ev, common_path) in sorted(module_dirs.items()):
        project = project_roots.get(common_path.parent.resolve())
        if project is None:
            project = ProjectUnit(
                root=common_path.parent.resolve(),
                rel=str(common_path.parent.resolve().relative_to(root)),
                name=common_path.parent.name,
                common=evaluate_file(common_path, VarTable()),
            )
            project_roots[project.root] = project
        table = VarTable()
        ev2 = evaluate_file(directory / ev.path.name, table)
        module = Module(
            dir=directory,
            rel=str(directory.relative_to(root)) if directory != root else ".",
            project=project,
            variant=infer_variant(project.root, directory),
            makefile=ev2,
            common=evaluate_file(common_path, VarTable()) if common_path else project.common,
            vars=table,
        )
        _read_vars(module, table)
        _collect_sources(module, table, root)
        project.modules.append(module)
        tree.modules.append(module)

    tree.projects = sorted(project_roots.values(), key=lambda p: p.rel)
    order = _recurse_order(root, tree)
    for m in tree.modules:
        m.order = order.get(m.dir, 10 ** 6)
    tree.modules.sort(key=lambda m: (m.order, m.rel))
    return tree


def _declares_level(ev: EvaluatedFile, table: VarTable) -> bool:
    for stmt in ev.statements:
        if getattr(stmt, "name", None) == "LIST":
            return True
    return bool(table.raw("LIST").strip())


def lib_edges(tree: Tree) -> List[Tuple[Module, Module, str]]:
    """(consumer, producer, stem) for every resolved in-tree library link."""
    edges: List[Tuple[Module, Module, str]] = []
    by_name: Dict[str, List[Module]] = {}
    for m in tree.modules:
        if m.is_library:
            by_name.setdefault(m.name, []).append(m)
    for consumer in tree.modules:
        for stem in consumer.libs:
            for producer in by_name.get(stem, []):
                if producer is consumer:
                    continue
                edges.append((consumer, producer, stem))
    return edges


def compatible(consumer: Module, producer: Module) -> bool:
    if consumer.variant is None or producer.variant is None:
        return True
    return (consumer.variant.cpu == producer.variant.cpu
            and consumer.variant.os == producer.variant.os)
