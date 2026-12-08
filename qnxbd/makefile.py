"""A small, dependency-free GNU make reader for QNX buildfiles.

The QNX SDP build system is a thin layer of conventions on top of GNU make:
every directory holds a ``Makefile`` that either recurses (``recurse.mk``) or
includes the project's ``common.mk``, which ends with ``qtargets.mk``.  To
reason about that tree we need more than a grep: conditional blocks change
which variables exist, ``+=`` accumulates values, ``define`` blocks carry
PINFO text, and includes decide whether a file is even part of the build.

This module evaluates the subset of make that QNX buildfiles use, keeping
source locations so that diagnostics can point at a line.  It is deliberately
not a make: recipes are recorded but never run, and unknown constructs are
skipped with a note instead of failing the scan.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Tuple

# ---------------------------------------------------------------------------
# Values
# ---------------------------------------------------------------------------

RECURSIVE = "recursive"
SIMPLE = "simple"


@dataclass
class Var:
    """A make variable, remembering where it was last assigned."""

    name: str
    value: str
    flavor: str = RECURSIVE
    file: Optional[Path] = None
    line: int = 0

    def expanded(self, table: "VarTable") -> str:
        return table.expand(self.value) if self.flavor == RECURSIVE else self.value


class VarTable:
    """Variable table with make expansion semantics and function support."""

    def __init__(self, parent: Optional["VarTable"] = None) -> None:
        self._vars: Dict[str, Var] = {}
        self.parent = parent
        self.notes: List[str] = []

    # -- mapping ------------------------------------------------------------
    def get(self, name: str) -> Optional[Var]:
        if name in self._vars:
            return self._vars[name]
        if self.parent is not None:
            return self.parent.get(name)
        return None

    def __contains__(self, name: str) -> bool:
        return self.get(name) is not None

    def raw(self, name: str) -> str:
        var = self.get(name)
        return "" if var is None else var.expanded(self)

    def literal(self, name: str) -> str:
        """The stored text, without expansion.

        Useful for values that legitimately contain QNX's *_ROOT macros, which
        only exist once the framework makefiles are present.
        """
        var = self.get(name)
        return "" if var is None else var.value

    def set(self, name: str, value: str, flavor: str = RECURSIVE,
            file: Optional[Path] = None, line: int = 0) -> None:
        self._vars[name] = Var(name, value, flavor, file, line)

    def append(self, name: str, value: str, file: Optional[Path] = None,
               line: int = 0) -> None:
        old = self.get(name)
        if old is None:
            self.set(name, value, RECURSIVE, file, line)
            return
        if old.flavor == SIMPLE:
            joined = (old.value + " " + value).strip() if old.value else value
            self.set(name, joined, SIMPLE, file, line)
        else:
            joined = (old.value + " " + value).strip() if old.value else value
            self.set(name, joined, RECURSIVE, file, line)

    def items(self) -> Iterable[Tuple[str, Var]]:
        return self._vars.items()

    # -- expansion ----------------------------------------------------------
    def expand(self, text: str) -> str:
        out: List[str] = []
        i, n = 0, len(text)
        while i < n:
            ch = text[i]
            if ch != "$":
                out.append(ch)
                i += 1
                continue
            if i + 1 >= n:
                out.append("$")
                break
            nxt = text[i + 1]
            if nxt == "$":
                out.append("$")
                i += 2
            elif nxt in "({":
                close = ")" if nxt == "(" else "}"
                body, end = self._read_body(text, i + 2, nxt, close)
                if end is None:           # unbalanced; keep the raw text
                    out.append(text[i:])
                    break
                out.append(self._expand_body(body))
                i = end
            else:                          # $X single character variable
                out.append(self.raw(nxt))
                i += 2
        return "".join(out)

    @staticmethod
    def _read_body(text: str, start: int, opener: str, closer: str
                   ) -> Tuple[str, Optional[int]]:
        depth = 1
        i = start
        while i < len(text):
            ch = text[i]
            if ch == opener:
                depth += 1
            elif ch == closer:
                depth -= 1
                if depth == 0:
                    return text[start:i], i + 1
            i += 1
        return text[start:], None

    def _expand_body(self, body: str) -> str:
        # A function call is a known function name followed by whitespace.
        m = re.match(r"([a-zA-Z][a-zA-Z0-9_-]*)[ \t]+(.*)$", body, re.S)
        if m and m.group(1) in _FUNCTIONS:
            return self._call(m.group(1), m.group(2))
        # Substitution reference: $(SRCS:.c=.o)
        sub = re.match(r"^([A-Za-z_][A-Za-z0-9_.\-]*):([^=]*)=(.*)$", body, re.S)
        if sub and self.get(sub.group(1)) is not None:
            name, frm, to = sub.group(1), sub.group(2), sub.group(3)
            words = self.raw(name).split()
            if "%" in frm:
                return _join_words(_patsubst(frm, to, w) for w in words)
            return _join_words(
                (w[: -len(frm)] + to) if frm and w.endswith(frm) else w
                for w in words)
        return self.raw(body)

    # -- functions ----------------------------------------------------------
    def _call(self, name: str, argtext: str) -> str:
        expand = self.expand
        if name == "strip":
            return " ".join(expand(argtext).split())
        if name == "dir":
            return _join_words(_dir(w) for w in expand(argtext).split())
        if name == "notdir":
            return _join_words(Path(w).name for w in expand(argtext).split())
        if name == "suffix":
            return _join_words(_suffix(w) for w in expand(argtext).split())
        if name == "basename":
            return _join_words(_basename(w) for w in expand(argtext).split())
        if name in ("addprefix", "addsuffix"):
            args = _split_args(argtext)
            if len(args) < 2:
                return ""
            prefix, words = expand(args[0]), expand(args[1]).split()
            if name == "addprefix":
                return _join_words(prefix + w for w in words)
            return _join_words(w + prefix for w in words)
        if name == "subst":
            args = _split_args(argtext)
            if len(args) < 3:
                return ""
            frm, to, text = expand(args[0]), expand(args[1]), expand(" ".join(args[2:]))
            if frm == "":
                return text
            return text.replace(frm, to)
        if name == "patsubst":
            args = _split_args(argtext)
            if len(args) < 3:
                return ""
            pat, repl, text = expand(args[0]), expand(args[1]), expand(" ".join(args[2:]))
            return _join_words(_patsubst(pat, repl, w) for w in text.split())
        if name in ("filter", "filter-out"):
            args = _split_args(argtext)
            if len(args) < 2:
                return ""
            pats, words = expand(args[0]).split(), expand(" ".join(args[1:])).split()
            keep = name == "filter"
            return _join_words(w for w in words
                               if any(_pat_match(p, w) for p in pats) == keep)
        if name == "findstring":
            args = _split_args(argtext)
            if len(args) < 2:
                return ""
            needle, hay = expand(args[0]), expand(args[1])
            return needle if needle in hay else ""
        if name in ("word", "wordlist"):
            args = _split_args(argtext)
            words = expand(args[-1]).split()
            try:
                if name == "word":
                    idx = int(expand(args[0]))
                    return words[idx - 1] if 0 < idx <= len(words) else ""
                start, end = int(expand(args[0])), int(expand(args[1]))
                return _join_words(words[start - 1:end])
            except (ValueError, IndexError):
                return ""
        if name == "words":
            return str(len(expand(argtext).split()))
        if name in ("firstword", "lastword"):
            words = expand(argtext).split()
            if not words:
                return ""
            return words[0] if name == "firstword" else words[-1]
        if name == "sort":
            return _join_words(sorted(set(expand(argtext).split())))
        if name == "wildcard":
            self.notes.append(f"wildcard({argtext}) is not expanded by qnxbd")
            return ""
        if name == "foreach":
            args = _split_args(argtext)
            if len(args) < 3:
                return ""
            var = expand(args[0]).strip()
            saved = self.get(var)
            out: List[str] = []
            for item in expand(args[1]).split():
                self.set(var, item, SIMPLE)
                out.append(expand(" ".join(args[2:])))
            if saved is None:
                self._vars.pop(var, None)
            else:
                self._vars[var] = saved
            return " ".join(x for x in out if x)
        if name == "call":
            args = _split_args(argtext)
            if not args:
                return ""
            fname = expand(args[0]).strip()
            fn = self.get(fname)
            if fn is None:
                return ""
            saved: Dict[str, Optional[Var]] = {}
            for idx, arg in enumerate(args[1:], start=1):
                saved[str(idx)] = self.get(str(idx))
                self.set(str(idx), expand(arg), SIMPLE)
            result = self.expand(fn.value)
            for key, val in saved.items():
                if val is None:
                    self._vars.pop(key, None)
                else:
                    self._vars[key] = val
            return result
        if name == "if":
            args = _split_args(argtext, limit=3)
            cond = expand(args[0]).strip() if args else ""
            if cond:
                return expand(args[1]) if len(args) > 1 else ""
            return expand(args[2]) if len(args) > 2 else ""
        if name == "origin":
            var = expand(argtext).strip()
            if var in self:
                return "file"
            return "undefined"
        if name in ("error", "warning", "info"):
            if name in ("error", "warning"):
                self.notes.append(f"$({name} {expand(argtext)})")
            return ""
        if name == "shell":
            self.notes.append("$(shell ...) is not executed by qnxbd")
            return ""
        if name in ("realpath", "abspath"):
            return expand(argtext)
        return ""


_FUNCTIONS = {
    "strip", "dir", "notdir", "suffix", "basename", "addprefix", "addsuffix",
    "subst", "patsubst", "filter", "filter-out", "findstring", "word",
    "wordlist", "words", "firstword", "lastword", "sort", "wildcard",
    "foreach", "call", "if", "origin", "error", "warning", "info", "shell",
    "realpath", "abspath",
}


def _split_args(text: str, limit: int = 0) -> List[str]:
    """Split make function arguments on commas that are not nested."""
    parts: List[str] = []
    depth = 0
    cur: List[str] = []
    for ch in text:
        if ch in "({":
            depth += 1
        elif ch in ")}":
            depth -= 1
        if ch == "," and depth == 0 and (limit == 0 or len(parts) < limit - 1):
            parts.append("".join(cur))
            cur = []
            continue
        cur.append(ch)
    parts.append("".join(cur))
    return parts


def _join_words(words: Iterable[str]) -> str:
    return " ".join(w for w in words if w)


def _dir(word: str) -> str:
    idx = word.rfind("/")
    return "./" if idx < 0 else word[: idx + 1]


def _suffix(word: str) -> str:
    base = word.rsplit("/", 1)[-1]
    idx = base.rfind(".")
    return "" if idx <= 0 else base[idx:]


def _basename(word: str) -> str:
    idx = word.rfind(".")
    stem = word[:idx] if idx > word.rfind("/") else word
    return stem


def _pat_match(pattern: str, word: str) -> bool:
    if "%" not in pattern:
        return pattern == word
    pre, _, post = pattern.partition("%")
    return (word.startswith(pre) and word.endswith(post)
            and len(word) >= len(pre) + len(post))


def _patsubst(pattern: str, repl: str, word: str) -> str:
    if not _pat_match(pattern, word):
        return word
    if "%" not in pattern:
        return repl
    pre, _, post = pattern.partition("%")
    stem = word[len(pre): len(word) - len(post) if post else None]
    return repl.replace("%", stem, 1) if "%" in repl else repl


# ---------------------------------------------------------------------------
# Statements
# ---------------------------------------------------------------------------


@dataclass
class Assign:
    name: str
    op: str
    value: str
    line: int


@dataclass
class Define:
    name: str
    body: str
    line: int


@dataclass
class Include:
    expr: str
    optional: bool
    line: int


@dataclass
class Cond:
    kind: str                      # ifdef ifndef ifeq ifneq else endif
    args: str
    line: int


@dataclass
class Rule:
    targets: str
    prereqs: str
    line: int


@dataclass
class Recipe:
    text: str
    line: int


@dataclass
class Raw:
    text: str
    line: int


Statement = object

_ASSIGN_RE = re.compile(r"^([A-Za-z_][A-Za-z0-9_.\-]*)\s*(::=|:=|\?=|\+=|=)\s*(.*)$")
_INCLUDE_RE = re.compile(r"^(-?include|sinclude)\s+(.*)$")
_COND_RE = re.compile(r"^(ifdef|ifndef|ifeq|ifneq|else|endif)\b\s*(.*)$")
_DEFINE_RE = re.compile(r"^define\s+([A-Za-z_][A-Za-z0-9_.\-]*)(\s*:?=)?\s*$")


def logical_lines(text: str) -> List[Tuple[int, str]]:
    """Join backslash continuations, remembering the first physical line."""
    out: List[Tuple[int, str]] = []
    buf: List[str] = []
    start = 0
    for no, raw in enumerate(text.splitlines(), start=1):
        if not buf:
            start = no
        if raw.endswith("\\"):
            buf.append(raw[:-1])
            continue
        buf.append(raw)
        out.append((start, "".join(buf)))
        buf = []
    if buf:
        out.append((start, "".join(buf)))
    return out


def strip_comment(line: str) -> str:
    out: List[str] = []
    escaped = False
    for ch in line:
        if escaped:
            out.append(ch)
            escaped = False
        elif ch == "\\":
            out.append(ch)
            escaped = True
        elif ch == "#":
            break
        else:
            out.append(ch)
    return "".join(out)


def parse_statements(text: str) -> List[Statement]:
    stmts: List[Statement] = []
    lines = logical_lines(text)
    i = 0
    while i < len(lines):
        no, line = lines[i]
        i += 1
        if line.startswith("\t"):
            stmts.append(Recipe(line[1:], no))
            continue
        body = strip_comment(line).rstrip()
        if not body.strip():
            continue
        m = _DEFINE_RE.match(body.strip())
        if m:
            name = m.group(1)
            body_lines: List[str] = []
            while i < len(lines):
                _, nxt = lines[i]
                i += 1
                if nxt.strip() == "endef":
                    break
                body_lines.append(nxt[1:] if nxt.startswith("\t") else nxt)
            stmts.append(Define(name, "\n".join(body_lines), no))
            continue
        m = _INCLUDE_RE.match(body.strip())
        if m:
            stmts.append(Include(m.group(2).strip(), m.group(1) != "include", no))
            continue
        m = _COND_RE.match(body.strip())
        if m:
            stmts.append(Cond(m.group(1), m.group(2).strip(), no))
            continue
        m = _ASSIGN_RE.match(body)
        if m and not body.startswith("export "):
            stmts.append(Assign(m.group(1), m.group(2), m.group(3), no))
            continue
        if ":" in body and not body.startswith("("):
            targets, _, prereqs = body.partition(":")
            if "=" not in targets:
                stmts.append(Rule(targets.strip(), prereqs.strip(), no))
                continue
        stmts.append(Raw(body, no))
    return stmts


# ---------------------------------------------------------------------------
# Evaluation
# ---------------------------------------------------------------------------


@dataclass
class IncludeRecord:
    expr: str
    expanded: str
    resolved: Optional[Path]
    optional: bool
    file: Path
    line: int


@dataclass
class EvaluatedFile:
    path: Path
    statements: List[Statement]
    includes: List[IncludeRecord] = field(default_factory=list)
    framework_includes: List[str] = field(default_factory=list)
    missing_includes: List[IncludeRecord] = field(default_factory=list)
    unknown_directives: List[Raw] = field(default_factory=list)
    notes: List[str] = field(default_factory=list)

    def included_names(self) -> List[str]:
        return [i.expanded.rsplit("/", 1)[-1] for i in self.includes]

    def has_include(self, name: str) -> bool:
        """True when an include of *name* was seen, framework or local."""
        if name in self.framework_includes:
            return True
        return any(rec.expr.find(name) >= 0 or rec.expanded.endswith(name)
                   for rec in self.includes)

    def include_line(self, name: str) -> Optional[int]:
        for rec in self.includes:
            if name in rec.expr or rec.expanded.endswith(name):
                return rec.line
        return None


FRAMEWORK_FILES = ("qtargets.mk", "qrules.mk", "qconfig.mk", "recurse.mk",
                   "qcommon.mk", "qfuncs.mk", "qmacros.mk")

#: An include written through one of these macros points into the QNX SDP
#: installation, which qnxbd does not have; it is neither local nor missing.
FRAMEWORK_MACROS = ("$(MKFILES_ROOT)", "$(QNX_TARGET)", "$(QCONFIG)",
                    "$(QNX_HOST)", "$(INSTALL_ROOT_", "$(USE_ROOT_",
                    "$(QRDIR)", "$(QLOCALE_ROOT)")

_SKIP_DIRS = {".git", ".hg", ".svn", "node_modules", "__pycache__"}


def is_makefile(path: Path) -> bool:
    return path.name in ("Makefile", "makefile", "GNUmakefile")


_PARSE_CACHE: Dict[Tuple[str, int, int], List[Statement]] = {}


def parse_cached(path: Path) -> List[Statement]:
    """Parse a file once per (path, mtime, size); a scan reads files 3-4 times."""
    try:
        stat = path.stat()
    except OSError:
        return []
    key = (str(path), stat.st_mtime_ns, stat.st_size)
    cached = _PARSE_CACHE.get(key)
    if cached is not None:
        return cached
    statements = parse_statements(_read(path))
    _PARSE_CACHE[key] = statements
    return statements


def evaluate_file(path: Path, table: VarTable,
                  seen: Optional[set] = None) -> EvaluatedFile:
    """Evaluate *path* in *table*, following local includes."""
    seen = set() if seen is None else seen
    key = str(path.resolve()) if path.exists() else str(path)
    result = EvaluatedFile(path=path, statements=parse_cached(path))
    if key in seen:
        result.notes.append(f"include cycle stopped at {path}")
        return result
    seen.add(key)

    # Conditional stack: (parent_active, taken, active)
    stack: List[List[bool]] = []
    active = True

    for stmt in result.statements:
        if isinstance(stmt, Cond):
            kind = stmt.kind
            if kind in ("ifdef", "ifndef", "ifeq", "ifneq"):
                if not active:
                    stack.append([False, True, False])
                    continue
                truth = _condition(kind, stmt.args, table)
                stack.append([True, truth, truth])
                active = truth
            elif kind == "else":
                if not stack:
                    result.unknown_directives.append(Raw("else", stmt.line))
                    continue
                parent, taken, _ = stack[-1]
                if len(stmt.args.split()) > 1 and stmt.args.startswith(("ifdef", "ifeq", "ifneq", "ifndef")):
                    inner_kind, _, inner = stmt.args.partition(" ")
                    truth = _condition(inner_kind, inner, table) if parent and not taken else False
                    stack[-1] = [parent, taken or truth, truth]
                    active = parent and truth
                else:
                    stack[-1] = [parent, True, not taken]
                    active = parent and not taken
            elif kind == "endif":
                if stack:
                    parent, _, _ = stack.pop()
                    active = parent
            continue

        if not active:
            if isinstance(stmt, Include):
                continue
            continue

        if isinstance(stmt, Assign):
            _assign(stmt, table, path)
        elif isinstance(stmt, Define):
            table.set(stmt.name, stmt.body, RECURSIVE, path, stmt.line)
        elif isinstance(stmt, Include):
            rec = _include(stmt, table, path, result, seen)
            if rec is not None:
                result.includes.append(rec)
        elif isinstance(stmt, Raw):
            result.unknown_directives.append(stmt)
    result.notes.extend(table.notes)
    table.notes.clear()
    return result


def _read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def _cond_value(table: VarTable, text: str) -> str:
    text = table.expand(text.strip())
    if len(text) >= 2 and text[0] == text[-1] and text[0] in "\"'":
        text = text[1:-1]
    return text


def _condition(kind: str, args: str, table: VarTable) -> bool:
    if kind in ("ifdef", "ifndef"):
        name = args.split()[0] if args.split() else ""
        defined = bool(table.raw(name).strip())
        return defined if kind == "ifdef" else not defined
    a, b = _cond_pair(args)
    left, right = _cond_value(table, a), _cond_value(table, b)
    return (left == right) if kind == "ifeq" else (left != right)


def _cond_pair(args: str) -> Tuple[str, str]:
    args = args.strip()
    if not args:
        return "", ""
    if args.startswith("(") and args.endswith(")"):
        # ifeq (a,b) — the parentheses are delimiters, commas separate args.
        parts = _split_args(args[1:-1], limit=2)
        first = parts[0].strip()
        rest = parts[1].strip() if len(parts) > 1 else ""
        return first, rest
    if args[0] in "\"'":
        quote = args[0]
        end = args.find(quote, 1)
        if end > 0:
            first = args[1:end]
            rest = args[end + 1:].lstrip(" ,")
            if len(rest) >= 2 and rest[0] == rest[-1] and rest[0] in "\"'":
                rest = rest[1:-1]
            return first, rest
    if "," in args:
        first, rest = args.split(",", 1)
        return first.strip(), rest.strip().strip("\"'")
    return args, ""


def _assign(stmt: Assign, table: VarTable, path: Path) -> None:
    op = stmt.op
    if op == "=":
        table.set(stmt.name, stmt.value, RECURSIVE, path, stmt.line)
    elif op in (":=", "::="):
        table.set(stmt.name, table.expand(stmt.value), SIMPLE, path, stmt.line)
    elif op == "?=":
        if stmt.name not in table:
            table.set(stmt.name, stmt.value, RECURSIVE, path, stmt.line)
    elif op == "+=":
        table.append(stmt.name, stmt.value, path, stmt.line)


def _include(stmt: Include, table: VarTable, path: Path,
             result: EvaluatedFile, seen: set) -> Optional[IncludeRecord]:
    expanded = table.expand(stmt.expr).strip()
    if not expanded:
        result.missing_includes.append(
            IncludeRecord(stmt.expr, expanded, None, stmt.optional, path, stmt.line))
        return None
    base = expanded.rsplit("/", 1)[-1]
    # Framework includes point into $QNX_TARGET/usr/include/mk, which exists
    # only on a machine with QNX SDP installed.  Record the name either way.
    if base in FRAMEWORK_FILES or any(m in stmt.expr for m in FRAMEWORK_MACROS):
        result.framework_includes.append(base or stmt.expr)
        return IncludeRecord(stmt.expr, expanded, None, stmt.optional, path,
                             stmt.line)
    candidates = []
    target = Path(expanded)
    if target.is_absolute():
        candidates.append(target)
    else:
        candidates.append(path.parent / expanded)
        candidates.append(path.parent / base)
    resolved = next((c for c in candidates if c.is_file()), None)
    rec = IncludeRecord(stmt.expr, expanded, resolved, stmt.optional, path, stmt.line)
    if resolved is not None:
        nested = evaluate_file(resolved, table, seen)
        result.includes.extend(nested.includes)
        result.framework_includes.extend(nested.framework_includes)
        result.missing_includes.extend(nested.missing_includes)
        result.unknown_directives.extend(nested.unknown_directives)
        result.notes.extend(nested.notes)
    else:
        result.missing_includes.append(rec)
    return rec
