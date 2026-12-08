# Design notes

## The problem

A QNX product tree is a set of conventions that only `make` understands:

- directories are levels (`<section>/<project>/nto/<cpu>/<variant>`), and the
  level is inferred from the *path*, not declared anywhere;
- most `Makefile`s contain nothing but `include recurse.mk`;
- the bottom level includes the project's `common.mk`, which ends by pulling in
  `$QNX_TARGET/usr/include/mk/qtargets.mk`;
- libraries are named by *stems* in `LIBS`, and the QNX rules add `-l`;
- shared objects get an internal name from `SO_VERSION`;
- build order is "walk subdirectories in sorted order", modified by
  `EARLY_DIRS`, `LATE_DIRS` and `Makefile.dnm`.

Every one of those is invisible to the compiler and to most review tools. The
failure surfaces at the end of a cross-build: `undefined reference`, an empty
image, a missing usage message, or a `.so` that loads under the wrong name.

`qnxbd` closes that gap on the host side: it reads the tree the way the QNX
makefiles do and reports the consequences before you invoke `qcc`.

## Non-goals

- It does not run `make`, `qcc`, or anything from the tree it inspects.
- It does not replace a build. It predicts the *class* of failures that come
  from the conventions, not C errors.
- It does not need a QNX SDK, and therefore cannot open the framework files;
  it treats them as known-by-name interfaces.

## Architecture

```
qnxbd/
  makefile.py    GNU make subset: tokenizer, conditional evaluation, includes,
                 variable flavours, 30 functions, substitution references
  model.py       tree → projects, variant dirs, inferred levels, module
                 settings, source discovery, recursion order, library edges
  rules.py       rule registry + 31 checks + diagnostics + fix descriptions
  fixer.py       applies safe edits, bottom-up per file, with a diff
  graph.py       DOT / Mermaid / SVG library graph
  reports.py     text, JSON, SARIF 2.1.0, standalone HTML
  initgen.py     generates a convention-clean project tree
  cli.py         argparse front end, exit codes, output selection
```

Data flows one way: files → `makefile` (statements + evaluated variables) →
`model` (objects) → `rules` (diagnostics) → `reports`. The model is the only
place that knows QNX semantics; rules read it and stay declarative.

## Why a model instead of pattern matching

A regex can find `LIBS+=-l`. It cannot answer these, which the rules need:

```make
ifeq ($(PLATFORM),aarch64le)
LIBS += $(SENSOR_LIBS)
else
LIBS += sensor_bus_fallback
endif
```

```make
include ../../../common.mk      # which project does this belong to?
```

```make
LIST=OS CPU VARIANT             # squashed level: three path levels, one dir
```

So `makefile.py` evaluates conditionals and includes with real variable
semantics, and `model.py` reconstructs the level hierarchy from the path
components read bottom-up (`VARIANT1`, `CPU`, `OS`, `SECTION`, `PROJECT`), the
same order the QNX documentation specifies.

The evaluator deliberately does not execute `$(shell ...)` or expand
`$(wildcard ...)`. Both run or read outside the file being inspected; the first
is a security question for a tool that is pointed at other people's trees, and
the second produces values that depend on the checkout. When a value stays
unknown, rules that need it stay silent — silence is a valid outcome, a wrong
finding is not.

## The model

| Concept | How it is derived |
|---------|-------------------|
| project | a directory containing `common.mk` |
| variant dir | a `Makefile` whose local `include` resolves to a `common.mk` |
| level | path components below the project, read right to left: variant, cpu, os, section |
| kind | distinguished variant names: `a` → static, `so`/`dll` → shared, `shared` → archive for a `.so`, otherwise executable |
| `INSTALLDIR` default | `bin` for executables, `lib/dll` for DLLs, `lib` for archives (model convention; qtargets.mk documents `bin` and `lib/dll`) |
| `USEFILE` default | `$(PROJECT_ROOT)/$(NAME).use` for executables, none for libraries |
| build order | depth-first, subdirectories sorted, `EARLY_DIRS` first, `LATE_DIRS` last, `Makefile.dnm` prunes a directory |

Levels are inferred conservatively. `project/nto/aarch64le/o` is unambiguous;
`project/nto-aarch64le-o` is recognised as an `addvariant`-style squashed
directory; anything else raises `QBD303` ("cannot infer") instead of guessing.

## Rule design

1. **Every rule cites a documentation page.** `qnxbd explain QBD402` prints the
   paragraph the rule encodes. A rule whose rationale cannot be pointed at does
   not belong in the registry.
2. **Silence over guessing.** Unresolved values, framework includes, and
   `$(shell)` output suppress checks rather than produce findings.
3. **One finding per cause.** A value in `common.mk` is shared by every CPU, so
   diagnostics are de-duplicated by (rule, file, line, message); a link finding
   is grouped per consumer and stem instead of per producer variant.
4. **Severity means consequence.** `error` = the build or the artifact is wrong;
   `warning` = it is wrong under conditions a reviewer should check;
   `info` = style or a documented default is being relied on.
5. **Fixes are mechanical or absent.** Only three rules offer a fix, and each
   rewrites one line or appends one macro. Anything requiring judgement stays a
   hint.

## Fix safety

`qnxbd fix` never writes without `--apply`, prints a unified diff first, applies
edits from the last line of a file to the first so earlier line numbers stay
valid, and refuses to touch a `common.mk` that contains a `# Postset` section —
after the `qtargets.mk` include, macro order changes meaning, so a text append
would be wrong. Tests assert both the diff output and that applying the fixes
leaves a tree with no remaining fixable findings.

## Reporting

- **text** is ordered by file then line, groups hints under each finding, and
  ends with a count line; colour is opt-out (`--color never`) so it is readable
  in CI logs.
- **JSON** (`qnxbd.report/1`) carries the summary, the project tree with every
  module, the variant list, and diagnostics with fix metadata — enough for
  another tool to act without re-parsing.
- **SARIF 2.1.0** maps rules to `driver.rules` so GitHub code scanning can
  annotate pull requests.
- **HTML** is one file, no network: server-rendered findings (works without
  JavaScript and prints correctly), an embedded JSON copy for filtering, a
  variant matrix, and an SVG dependency graph laid out deterministically in
  Python so two runs on the same tree produce the same picture.

## Testing

| Layer | What is asserted |
|-------|------------------|
| `test_makefile.py` | expansion, functions, flavours, conditionals, includes, cycles, comment and continuation handling |
| `test_model.py` | level inference (all layouts), variant kinds, defaults, source discovery, `EARLY_DIRS`/`LATE_DIRS`/`.dnm`, edge compatibility |
| `test_rules.py` | one fixture per rule that must trigger it, plus three trees that must produce **zero** findings |
| `test_cli.py` | exit codes for each `--fail-on`, JSON schema, SARIF structure, HTML contents, dry-run vs `--apply` |
| `test_init.py` | generated trees are convention-clean, files exist, `--force` semantics |

The most valuable property is the negative one: `qnxbd init` produces a tree and
`qnxbd scan` on it must return an empty list. That closes the loop between the
generator and the rules — if either drifts, a test fails.

`tools/corpus_check.py` adds a third opinion: it scans public QNX sample
projects from QNX's own GitLab. Those runs found two false positives during
development (a `$(MKFILES_ROOT)/qmacros.mk` include treated as missing, and
`USEFILE=$(NAME).use` not expanded), both fixed and covered by rules that now
treat framework macros as unresolvable.

## Performance

One pass over the tree: `os.walk` once, parse each file once (cached on
mtime+size), evaluate each variant `Makefile` twice (classification and module
model). On a container filesystem the 29-file example tree scans in ~120 ms and
QNX's `shim-demo` in ~50 ms. Cost is linear in the number of makefiles; the
largest public sample tested is under 10 ms per 10 files.

## Known limits

- Generated makefiles and `$(shell)` results are invisible.
- `$(wildcard ...)` is not expanded, so `SRCS=$(wildcard *.c)` cannot be
  verified file-by-file.
- `QBD402` assumes one top-level `make`; a workflow that stages libraries
  first will not see the failure the rule warns about.
- The `lib` default for archives is the QNX convention observed in trees and
  documentation, not a line in `qtargets.mk`.
