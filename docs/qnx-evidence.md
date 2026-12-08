# Evidence of QNX 8.0 use

The QNX Global Hackathon asks that a host-based developer tool show "output or
functionality specifically intended to build, analyze, test, deploy, debug, or
manage software for QNX 8.0". This page maps every QNX-specific behaviour in
qnxbd to the source file that implements it and to the documentation paragraph
it encodes, so a reviewer can verify the connection in a few minutes.

QNX version: **QNX SDP 8.0 (QNX Everywhere)** — documentation page timestamps of
November 5, 2026.

## 1. Where the QNX knowledge lives

| QNX convention | Implemented in | Documentation |
|----------------|----------------|---------------|
| `Makefile` per directory, `recurse.mk` at every non-bottom level | `model.build_tree`, `model._recurse_order` | [Conventions for Recursive Makefiles](https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.prog/topic/make_convent.html) |
| Level names `LIST=OS/CPU/VARIANT`, squashed `LIST=OS CPU VARIANT` | `model._declares_level`, `model.infer_variant`, `rules.QBD105` | [addvariant](https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.utilities/topic/a/addvariant.html), [Partial builds](https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.prog/topic/make_convent_PARTIAL.html) |
| Path → `VARIANT1`/`CPU`/`OS`/`SECTION`/`PROJECT` mapping, read bottom-up | `model.infer_variant` | [The common.mk file](https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.prog/topic/make_convent_COMMONMAN.html) |
| The four-line `QCONFIG` preamble | `rules.QBD102` | [The qconfig.mk include file](https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.prog/topic/make_convent_qconfig.mk.html) |
| `include $(MKFILES_ROOT)/qtargets.mk` closes `common.mk` | `rules.QBD101` | [The qtargets.mk include file](https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.prog/topic/make_convent_qtargets.mk.html) |
| `NAME` defaults to the project directory name | `model._read_vars`, `rules.QBD202` | [The qrules.mk include file](https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.prog/topic/make_convent_qrules.mk.html) |
| `INSTALLDIR` defaults to `bin` (executables) / `lib/dll` (DLLs), `/dev/null` disables install | `model._read_vars`, `rules.QBD203/204/306` | qtargets.mk |
| `USEFILE` defaults to `$(PROJECT_ROOT)/$(NAME).use` | `model._read_vars`, `rules.QBD205` | qtargets.mk |
| `LIBS` is a list of **stems**, `LIBPREF_`/`LIBPOST_` wrap a stem | `rules.QBD201`, `rules.QBD405` | qrules.mk |
| `SO_VERSION` names the shared object internally | `rules.QBD301` | qtargets.mk |
| Distinguished variants `a`, `so`, `dll`, `shared`, `o`, `g`, `be`, `le` | `model.Variant.kind`, `rules.QBD302/307` | [Recognized variant names](https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.prog/topic/make_convent_DISTINGUISHEDGENTLEMAN.html) |
| `EXTRA_SRCVPATH`, `SRCS`, `EXCLUDE_OBJS`, `EXTRA_OBJS` | `model._collect_sources`, `rules.QBD208/209/210` | qrules.mk |
| `CCFLAGS` reaches `qcc` only; C++ needs `CXXFLAGS` in SDP 8 | `rules.QBD207` | qrules.mk |
| `EARLY_DIRS`, `LATE_DIRS`, `Makefile.dnm`, sorted recursion | `model._recurse_order`, `rules.QBD402` | Conventions, Partial builds |
| `$(PROJECT_ROOT)`, `$(PRODUCT_ROOT)`, `$(SECTION_ROOT)` path macros | `model._expand_preserving_roots`, `model._resolve_root_path` | qrules.mk |
| Framework includes under `$QNX_TARGET/usr/include/mk` (`qconfig.mk`, `qrules.mk`, `qtargets.mk`, `qmacros.mk`, `recurse.mk`) | `makefile.FRAMEWORK_FILES`, `makefile.FRAMEWORK_MACROS` | qconfig.mk |

## 2. What a scan of a QNX tree shows

The example product in `examples/fleet_telemetry` follows the documented layout
and contains four deliberate mistakes. The output is the one in the README:

```
$ qnxbd scan examples/fleet_telemetry
agent_telemetry/common.mk:14
  error  QBD201  LIBS contains -lm; QNX expects stems such as `screen`.
sensor_bus/common.mk:11
  info   QBD301  sensor_bus is built as a shared object without an explicit SO_VERSION (default 1).
health_monitor/nto/aarch64le/o/Makefile
  error  QBD109  health_monitor/nto has no Makefile, so recurse.mk never reaches …
agent_telemetry/nto/aarch64le/o/Makefile
  warn   QBD402  agent_telemetry/nto/aarch64le/o links 'sensor_bus', but sensor_bus/nto/aarch64le/a is recursed later …
```

Each finding names the file and line a QNX developer would open, the rule, and
the paragraph of the Programmer's Guide that explains it.

## 3. Measured against trees its author did not write

`tools/corpus_check.py` downloads public projects from QNX's GitLab group
(`gitlab.com/qnx/projects`) over the API and scans them:

```
$ python tools/corpus_check.py
project                  projects modules variants errors warnings info
-----------------------------------------------------------------------
rpi-thermal                     1       1        1      0        0    2
rpi-gpio                        0       0        0      0        0    0
shim-demo                       1       2        2      0        0    1
rpi-mailbox                     1       1        1      0        0    0
rainbow-hat-qnx                 0       0        0      0        0    0
object-avoidance-rover          0       0        0      0        0    0
```

- `rpi-thermal`, `shim-demo` and `rpi-mailbox` use the recursive Makefile tree;
  qnxbd rebuilds their projects, variants and `LIBS` edges and reports no errors
  or warnings. The three `info` findings are the two `LIST=` tags that
  `rpi-thermal` omits and the implicit `SO_VERSION` in `shim-demo`.
- `rpi-gpio`, `rainbow-hat-qnx` and `object-avoidance-rover` are plain
  hand-written Makefiles that call `qcc -Vgcc_nto$(PLATFORM)` directly. qnxbd
  recognises them as non-convention trees and says nothing rather than guessing.

Two false positives were found this way and fixed before release:

| Symptom | Cause | Fix |
|---------|-------|-----|
| `include $(MKFILES_ROOT)/qmacros.mk` reported as missing | `MKFILES_ROOT` is undefined without an SDP, so the path expanded to `/qmacros.mk` | includes written through framework macros are recorded as framework, never as missing (`makefile.FRAMEWORK_MACROS`) |
| `USEFILE '$(NAME).use' does not exist` in `rpi-mailbox` | `USEFILE` was resolved without expanding `$(NAME)` | values are expanded with the `*_ROOT` macros preserved (`model._expand_preserving_roots`) |

## 4. Verify in two minutes

```console
$ git clone <this repository> && cd qnxbd
$ pip install .
$ qnxbd init demo --platform aarch64le --platform x86_64   # convention-clean tree
$ qnxbd scan demo                                          # no findings, exit 0
$ qnxbd scan examples/fleet_telemetry                      # four real defects
$ qnxbd explain QBD402                                     # the QNX rule behind it
$ qnxbd graph examples/fleet_telemetry --format dot | head # library edges
$ qnxbd report examples/fleet_telemetry -o report.html     # HTML with matrix + graph
```

No QNX installation is needed for any of these; the tool never invokes `qcc`,
`make`, or anything else from the tree.
