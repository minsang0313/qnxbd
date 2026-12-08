# qnxbd — QNX buildfile doctor

**Catch QNX SDP 8.0 makefile mistakes on your laptop, not in hour four of a cross-build.**

QNX builds are built out of conventions rather than a project file: every
directory carries a `Makefile`, most of them just `include recurse.mk`, the
bottom level includes the project's `common.mk`, and `common.mk` ends with
`qtargets.mk`. The level a directory sits at is read from its *path*
(`<project>/nto/<cpu>/<variant>`), the libraries you link are *stems* rather
than `-l` flags, shared objects need an `SO_VERSION`, and the build order is
whatever `recurse.mk` finds while walking subdirectories in sorted order.

None of that is checked by a compiler. A wrong path level, a missing
`Makefile` halfway down, an `-l` in `LIBS`, a `so` variant without
`SO_VERSION` — each shows up only after a full build, as a link error, an
empty image, or a binary that quietly lost its usage message.

`qnxbd` reads the tree the way those makefiles do, builds a model of the
projects and variants, and reports what a clean build would hit. It runs on
Linux, macOS and Windows with nothing but Python — no QNX SDK, no target
hardware, no build.

```console
$ qnxbd scan examples/fleet_telemetry
qnxbd 1.0.0  QNX buildfile doctor
scanning examples/fleet_telemetry
3 projects · 7 variant modules · 6 variants

agent_telemetry/common.mk:14
  error  QBD201  LIBS contains -lm; QNX expects stems such as `screen`.
           Write `LIBS+=screen` instead of `LIBS+=-lscreen`.
           fix: Remove -l prefixes from LIBS

sensor_bus/common.mk:11
  error  QBD301  sensor_bus is built as a shared object without SO_VERSION.
           Set `SO_VERSION=<n>` in common.mk.
           fix: Add SO_VERSION=1 after NAME

health_monitor/nto/aarch64le/o/Makefile
  error  QBD109  health_monitor/nto has no Makefile, so recurse.mk never
                 reaches health_monitor/nto/aarch64le/o.

3 errors · 2 warnings  (5 files)
```

## Install

```console
$ pip install .
$ qnxbd --version
```

Python 3.9 or newer, no third-party dependencies. From a checkout you can also
run it as a module: `python -m qnxbd scan .`.

## Quick start

```console
# 1. check an existing product tree
qnxbd scan path/to/product

# 2. see the variant matrix and the library graph
qnxbd matrix path/to/product
qnxbd graph path/to/product --format dot | dot -Tsvg > deps.svg

# 3. review the mechanical fixes, then apply them
qnxbd fix path/to/product            # unified diff, nothing written
qnxbd fix path/to/product --apply

# 4. share a report
qnxbd report path/to/product -o build-report.html

# 5. start a tree that is correct by construction
qnxbd init sensor_bus --kind lib --platform aarch64le --platform x86_64
```

`scan` exits `0` when clean, `1` when a finding at or above `--fail-on`
(default `error`) exists, and `2` on usage errors — so it drops straight into
CI or a pre-commit hook.

### Output formats

| Flag | Use |
|------|-----|
| `--format text` | terminal, grouped by file, hints and fix previews |
| `--format json` | `qnxbd.report/1` — summaries, projects, variants, diagnostics |
| `--format sarif` | SARIF 2.1.0 for GitHub code scanning and IDEs |

### In CI

```yaml
- run: pip install qnxbd
- run: qnxbd scan . --format sarif -o qnxbd.sarif
- uses: github/codeql-action/upload-sarif@v3
  with: { sarif_file: qnxbd.sarif }
```

`qnxbd scan` fails the job when an `error` is present; `--fail-on warning`
raises the bar, `--fail-on never` reports only.

## What it checks

31 rules across structure, module configuration, variants/install and linking.
`qnxbd rules` lists them; `qnxbd explain QBD201` prints one with the QNX
documentation it encodes. The full catalogue with bad/good examples is in
[`docs/rules.md`](docs/rules.md).

A few that find real bugs:

| Rule | What it catches |
|------|-----------------|
| `QBD101` | `common.mk` never includes `qtargets.mk` — `make` succeeds and produces nothing |
| `QBD109` | a directory on the `nto/<cpu>/<variant>` path has no `Makefile`, so recursion never reaches the variant |
| `QBD201` | `LIBS += -lscreen` — the makefile system adds `-l` itself, so you link `-l-lscreen` |
| `QBD301` | `so`/`dll` variant without `SO_VERSION` (mandatory in SDP 8) |
| `QBD402` | a project links a library that `recurse.mk` builds later in the same run |
| `QBD403` | a library exists in the tree but not for this CPU |
| `QBD307` | an `le`/`be` variant on x86, which the toolchain does not have |

Three rules carry mechanical fixes (`--fix`): strip `-l` prefixes from `LIBS`,
add the four-line QCONFIG block, add `SO_VERSION` after `NAME`. `qnxbd fix`
prints the diff first and only writes with `--apply`; it refuses to touch a
file with a "# Postset" section, where the ordering of macros matters.

## How it works

```
  Makefile files ──► makefile.py  (GNU make subset: conditionals, includes,
        │                          define/endef, expansion, functions)
        ▼
  model.py ────────► projects, variant dirs, levels (SECTION/OS/CPU/VARIANT),
        │            module settings, sources, recursion order (EARLY/LATE_DIRS,
        │            Makefile.dnm), library edges
        ▼
  rules.py ────────► 31 checks, each citing its QNX documentation page
        │
        ├──► reports.py  (text · JSON · SARIF · standalone HTML with SVG graph)
        ├──► fixer.py    (diff, then optional write)
        └──► graph.py    (DOT · Mermaid · SVG)
```

The parser evaluates the parts of make that QNX buildfiles actually use:
recursive and simple variables, `?=`/`+=`, `ifdef`/`ifeq`/`else`, `define`,
`include`, substitution references and 30 functions. `$(wildcard ...)` and
`$(shell ...)` are deliberately not executed — the tool never runs anything
from the tree it inspects, and rules stay silent when a value cannot be
resolved instead of guessing.

## Built for QNX SDP 8.0

Everything qnxbd knows comes from the QNX SDP 8.0 Programmer's Guide and the
files it documents (`qconfig.mk`, `qrules.mk`, `qtargets.mk`, `recurse.mk`
under `$QNX_TARGET/usr/include/mk`). [`docs/qnx-evidence.md`](docs/qnx-evidence.md)
maps each convention to the code that implements it:

- path-to-macro mapping (`VARIANT1`, `CPU`, `OS`, `SECTION`, `PROJECT`) from
  *The common.mk file*, and the resulting `CPUDIR`/`CPUVARDIR` rules;
- distinguished variant names (`o`, `a`, `so`, `dll`, `shared`, `g`, `be`, `le`)
  and what each one builds;
- `INSTALLDIR` defaults (`bin` for executables, `lib/dll` for DLLs, `/dev/null`
  disables install), `USEFILE` defaulting to `$(PROJECT_ROOT)/$(NAME).use`;
- `LIBS` as stems with `LIBPREF_`/`LIBPOST_` options, `SO_VERSION` as a
  mandatory internal name for shared objects;
- `LIST`, `EARLY_DIRS`, `LATE_DIRS`, `Makefile.dnm` recursion semantics;
- SDP 8's split between `CCFLAGS` (C only) and `CXXFLAGS` (C++).

### Build and run instructions

| Item | Value |
|------|-------|
| QNX version targeted | QNX SDP 8.0 (QNX Everywhere), documented against the 8.0 Programmer's Guide |
| Component type | host-based developer tool (Linux/macOS/Windows); no QNX target needed to run it |
| Host toolchain for the tool | Python 3.9+ standard library only (`pip install .`) |
| Toolchain of the trees it analyses | `qcc -Vgcc_nto<platform>` from SDP 8.0, as invoked by `qtargets.mk` / `qrules.mk` |
| Target of those trees | any SDP 8.0 target, including QEMU and Raspberry Pi 5 images |
| To scan an SDP tree | `qnxbd scan /path/to/product` (no `source qnxsdp-env.sh` required) |
| To type-check the tree's own build | `source ~/qnx800/qnxsdp-env.sh && make` |

## Validation

`tests/` holds 99 tests: parser and expansion semantics, the tree model,
one test per rule, the CLI contract (exit codes, JSON, SARIF, HTML), and the
`init` generator — including the property that every generated tree scans
clean.

`tools/corpus_check.py` runs the scanner over public QNX sample projects from
QNX's own GitLab (`gitlab.com/qnx/projects`) so the tool is measured against
trees its author did not write; results are recorded in
[`docs/qnx-evidence.md`](docs/qnx-evidence.md).

```console
$ python -m unittest discover -s tests -t .
Ran 99 tests in 0.23s
OK
```

## Limitations

- qnxbd reads buildfiles; it does not run `make` and cannot see generated
  makefiles or values produced by `$(shell ...)`.
- `$(wildcard ...)` is not expanded, so `SRCS=$(wildcard *.c)` is treated as
  declared-but-unknown rather than resolved.
- Rules about cross-project link order assume one top-level `make` run over
  the tree, which is the common case but not the only one.
- The QNX framework files ship with SDP; qnxbd recognises their includes by
  name rather than parsing an installed SDP.

## License

MIT © 2026 Minsang Kang. QNX is a trademark of BlackBerry Limited; this
project is not affiliated with or endorsed by BlackBerry or QNX.
