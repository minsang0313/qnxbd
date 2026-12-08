# Rule catalogue

Every rule below is a convention that the QNX SDP 8.0 common makefiles rely on.
Each one names the documentation page it encodes, states what a violation costs
you in practice, and shows the shape of the fix.

`qnxbd rules` prints this list; `qnxbd explain <ID>` prints one entry.

| ID | Severity | Rule | Tags | Fixable |
|----|----------|------|------|---------|

| `QBD101` | error | common.mk never includes qtargets.mk | structure | yes |
| `QBD102` | error | common.mk is missing the QCONFIG block | structure | yes |
| `QBD103` | error | bottom-level Makefile recurses instead of including common.mk | structure |  |
| `QBD104` | warning | common.mk exists but no variant directory builds it | structure |  |
| `QBD105` | info | recursive Makefile has no LIST tag | structure |  |
| `QBD106` | error | include of common.mk does not resolve | structure |  |
| `QBD108` | error | local include target is missing | structure |  |
| `QBD109` | error | recursion gap: a directory on the path has no Makefile | structure |  |
| `QBD201` | error | LIBS entries carry a linker -l prefix | link | yes |
| `QBD202` | error | module has no NAME | module |  |
| `QBD203` | warning | INSTALLDIR starts with a slash | install |  |
| `QBD204` | info | INSTALLDIR is not a standard destination | install |  |
| `QBD205` | warning | executable has no usage file | module |  |
| `QBD206` | info | PINFO block has no DESCRIPTION | module |  |
| `QBD207` | warning | C++ sources configured through CCFLAGS only | module |  |
| `QBD208` | error | EXTRA_SRCVPATH entry does not exist | module |  |
| `QBD209` | error | SRCS names a file that does not exist | module |  |
| `QBD210` | info | EXCLUDE_OBJS entries match no source | module |  |
| `QBD301` | info | shared object relies on the default SO_VERSION | variant | yes |
| `QBD302` | error | variant directory name is not a valid variant | variant |  |
| `QBD303` | warning | variant path cannot be interpreted | variant |  |
| `QBD304` | warning | the same variant is built in two directories | variant |  |
| `QBD305` | error | two modules install the same file for one variant | install |  |
| `QBD306` | warning | module installs into the wrong class of directory | install |  |
| `QBD307` | warning | endian variant on a fixed-endian CPU | variant |  |
| `QBD308` | info | variant classes differ between CPUs | variant |  |
| `QBD401` | error | library dependency cycle between projects | link |  |
| `QBD402` | warning | library is recursed after the module that links it | link |  |
| `QBD403` | error | in-tree library exists but not for this target | link |  |
| `QBD404` | warning | library stem is produced by more than one module | link |  |
| `QBD405` | warning | LIBPREF/LIBPOST names a library that is never linked | link |  |

## QBD101 — common.mk never includes qtargets.mk

**Severity:** error · **Tags:** structure · **fixable**

Without `include $(MKFILES_ROOT)/qtargets.mk` the project has no link or install rules, so `make` succeeds without producing anything.

Not this:

```make
# common.mk — installation and link rules never appear
NAME=sensor_bus
```
This:

```make
NAME=sensor_bus

include $(MKFILES_ROOT)/qtargets.mk
```
[QNX SDP 8.0 documentation](https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.prog/topic/make_convent_qtargets.mk.html)

## QBD102 — common.mk is missing the QCONFIG block

**Severity:** error · **Tags:** structure · **fixable**

The first four lines of common.mk load qconfig.mk, which defines the toolchain and install roots.  Without them the QNX variables that qtargets.mk relies on are undefined.

Not this:

```make
INSTALLDIR=usr/bin
NAME=app

include $(MKFILES_ROOT)/qtargets.mk
```
This:

```make
ifndef QCONFIG
QCONFIG=qconfig.mk
endif
include $(QCONFIG)

INSTALLDIR=usr/bin
NAME=app

include $(MKFILES_ROOT)/qtargets.mk
```
[QNX SDP 8.0 documentation](https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.prog/topic/make_convent_qconfig.mk.html)

## QBD103 — bottom-level Makefile recurses instead of including common.mk

**Severity:** error · **Tags:** structure

A directory with no subdirectories is the variant level; it must include the project's common.mk.  Recursing there builds nothing.

Not this:

```make
# nto/aarch64le/o/Makefile — no subdirectories here
include recurse.mk
```
This:

```make
# nto/aarch64le/o/Makefile
include ../../../common.mk
```
[QNX SDP 8.0 documentation](https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.prog/topic/make_convent.html)

## QBD104 — common.mk exists but no variant directory builds it

**Severity:** warning · **Tags:** structure

A common.mk with no variant directory below it is never reached by make, so the project silently builds nothing.

Not this:

```make
sensor_bus/
  common.mk          # nothing below it
```
This:

```make
sensor_bus/
  common.mk
  Makefile           # LIST=OS
  nto/aarch64le/o/Makefile
```
[QNX SDP 8.0 documentation](https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.prog/topic/make_convent.html)

## QBD105 — recursive Makefile has no LIST tag

**Severity:** info · **Tags:** structure

LIST names the directory level so partial builds (OSLIST, CPULIST, VARIANTLIST) and addvariant can find it.  A tree without LIST still builds everything with a plain `make`.

Not this:

```make
# Makefile
include recurse.mk
```
This:

```make
# Makefile
LIST=OS

include recurse.mk
```
[QNX SDP 8.0 documentation](https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.prog/topic/make_convent_PARTIAL.html)

## QBD106 — include of common.mk does not resolve

**Severity:** error · **Tags:** structure

The variant Makefile points at a common.mk that is not there; the build stops with 'No such file or directory'.

Not this:

```make
# nto/aarch64le/o/Makefile
include ../../common.mk    # common.mk lives one level higher
```
This:

```make
# nto/aarch64le/o/Makefile
include ../../../common.mk
```
[QNX SDP 8.0 documentation](https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.prog/topic/make_convent.html)

## QBD108 — local include target is missing

**Severity:** error · **Tags:** structure

An include that is not a QNX framework file (qconfig.mk, recurse.mk, qtargets.mk) must exist on disk before make can read it.

Not this:

```make
include $(QCONFIG)
include config.mk        # file does not exist
```
This:

```make
include $(QCONFIG)
include $(PROJECT_ROOT)/config.mk
```
[QNX SDP 8.0 documentation](https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.prog/topic/make_convent.html)

## QBD109 — recursion gap: a directory on the path has no Makefile

**Severity:** error · **Tags:** structure

recurse.mk only descends into directories that contain a Makefile, so a missing one in the middle of nto/<cpu>/<variant> hides every variant below it from a top-level make.

Not this:

```make
sensor_bus/Makefile            LIST=OS
sensor_bus/nto/                (no Makefile)
sensor_bus/nto/aarch64le/o/Makefile
```
This:

```make
sensor_bus/Makefile            LIST=OS
sensor_bus/nto/Makefile        LIST=CPU
sensor_bus/nto/aarch64le/Makefile  LIST=VARIANT
sensor_bus/nto/aarch64le/o/Makefile
```
[QNX SDP 8.0 documentation](https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.prog/topic/make_convent.html)

## QBD201 — LIBS entries carry a linker -l prefix

**Severity:** error · **Tags:** link · **fixable**

In the QNX makefile system LIBS is a list of library stems; the rules add -l themselves, so `-lscreen` becomes `-l-lscreen`.

Not this:

```make
LIBS += -lscreen -lcairo
```
This:

```make
LIBS += screen cairo
```
[QNX SDP 8.0 documentation](https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.prog/topic/make_convent_qrules.mk.html)

## QBD202 — module has no NAME

**Severity:** error · **Tags:** module

NAME defaults to the project directory name; when even that is empty the link step has no output name.

Not this:

```make
NAME=
```
This:

```make
NAME=sensor_bus
```
[QNX SDP 8.0 documentation](https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.prog/topic/make_convent_qrules.mk.html)

## QBD203 — INSTALLDIR starts with a slash

**Severity:** warning · **Tags:** install

INSTALLDIR is relative to the install root ($QNX_TARGET or INSTALL_ROOT_nto); a leading slash installs outside the staging tree.

Not this:

```make
INSTALLDIR=/usr/bin
```
This:

```make
INSTALLDIR=usr/bin
```
[QNX SDP 8.0 documentation](https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.prog/topic/make_convent_qtargets.mk.html)

## QBD204 — INSTALLDIR is not a standard destination

**Severity:** info · **Tags:** install

Binaries belong in bin/usr/bin/sbin/usr/sbin, libraries in lib or lib/dll; a non-standard path is legal but usually a typo.

[QNX SDP 8.0 documentation](https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.prog/topic/make_convent_qtargets.mk.html)

## QBD205 — executable has no usage file

**Severity:** warning · **Tags:** module

qtargets.mk embeds the usage message from USEFILE (default <project>/<NAME>.use).  A missing file leaves `use <cmd>` empty and breaks installs of the .use file.

Not this:

```make
# app.use missing; qtargets.mk looks for $(PROJECT_ROOT)/$(NAME).use
```
This:

```make
cd app && ./app --help 2> app.use   # or: USEFILE=
```
[QNX SDP 8.0 documentation](https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.prog/topic/make_convent_qtargets.mk.html)

## QBD206 — PINFO block has no DESCRIPTION

**Severity:** info · **Tags:** module

PINFO feeds the .pinfo file that `use -i` reads; DESCRIPTION is the field users see.

[QNX SDP 8.0 documentation](https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.prog/topic/make_convent_qtargets.mk.html)

## QBD207 — C++ sources configured through CCFLAGS only

**Severity:** warning · **Tags:** module

In QNX SDP 8 CCFLAGS reaches qcc but not q++; C++ flags must be set in the CXX equivalents.

Not this:

```make
CCFLAGS += -Wall -O2      # reaches qcc, not q++
```
This:

```make
CCFLAGS += -Wall -O2
CXXFLAGS += -Wall -O2
```
[QNX SDP 8.0 documentation](https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.prog/topic/make_convent_qrules.mk.html)

## QBD208 — EXTRA_SRCVPATH entry does not exist

**Severity:** error · **Tags:** module

The build searches EXTRA_SRCVPATH for sources; a stale path either fails the build or silently produces an empty image.

Not this:

```make
EXTRA_SRCVPATH=$(PRODUCT_ROOT)/source   # directory is gone
```
This:

```make
EXTRA_SRCVPATH=$(PRODUCT_ROOT)/src
```
[QNX SDP 8.0 documentation](https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.prog/topic/make_convent_qrules.mk.html)

## QBD209 — SRCS names a file that does not exist

**Severity:** error · **Tags:** module

SRCS is explicit here, so a missing file is a hard error at compile time rather than a silent empty build.

Not this:

```make
SRCS=main.c missing.c
```
This:

```make
SRCS=main.c sensor.c
```
[QNX SDP 8.0 documentation](https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.prog/topic/make_convent_qrules.mk.html)

## QBD210 — EXCLUDE_OBJS entries match no source

**Severity:** info · **Tags:** module

EXCLUDE_OBJS keeps objects from the bzip2-style 'share one source directory' pattern; stale names exclude nothing.

[QNX SDP 8.0 documentation](https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.prog/topic/make_convent_qrules.mk.html)

## QBD301 — shared object relies on the default SO_VERSION

**Severity:** info · **Tags:** variant · **fixable**

qtargets.mk gives a shared object the internal name lib<NAME>.so.1 by default; SDP 8 documents SO_VERSION as mandatory for that name, so a versioned library should set it explicitly.

Not this:

```make
NAME=sensor_bus
INSTALLDIR=usr/lib
```
This:

```make
NAME=sensor_bus
INSTALLDIR=usr/lib
SO_VERSION=1
```
[QNX SDP 8.0 documentation](https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.prog/topic/make_convent_qtargets.mk.html)

## QBD302 — variant directory name is not a valid variant

**Severity:** error · **Tags:** variant

Variant names are letters, digits and underscores joined by '.', '-' or '/'; anything else is not recognised by the common makefiles.

Not this:

```make
nto/aarch64le/o@2/      # '@' is not a variant character
```
This:

```make
nto/aarch64le/o.2/
```
[QNX SDP 8.0 documentation](https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.prog/topic/make_convent_DISTINGUISHEDGENTLEMAN.html)

## QBD303 — variant path cannot be interpreted

**Severity:** warning · **Tags:** variant

qnxbd could not derive OS/CPU/variant from the path; the layout is either squashed in an unsupported way or missing a level.

Not this:

```make
sensor_bus/aarch64le/o/    # two components: CPU, VARIANT
```
This:

```make
sensor_bus/nto/aarch64le/o/
```
[QNX SDP 8.0 documentation](https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.prog/topic/make_convent.html)

## QBD304 — the same variant is built in two directories

**Severity:** warning · **Tags:** variant

Two variant directories that map to the same OS/CPU/variant write the same output and install over each other.

Not this:

```make
sensor_bus/nto/x86_64/o/
sensor_bus/x86_64/o/        # same OS/CPU/VARIANT
```
This:

```make
sensor_bus/nto/x86_64/o/
```
[QNX SDP 8.0 documentation](https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.prog/topic/make_convent_DISTINGUISHEDGENTLEMAN.html)

## QBD305 — two modules install the same file for one variant

**Severity:** error · **Tags:** install

The install step copies <INSTALLDIR>/<NAME>; a collision silently overwrites one module with the other.

Not this:

```make
agent_a/  NAME=agent   INSTALLDIR=usr/bin
agent_b/  NAME=agent   INSTALLDIR=usr/bin
```
This:

```make
agent_a/  NAME=agent_a INSTALLDIR=usr/bin
agent_b/  NAME=agent_b INSTALLDIR=usr/bin
```
[QNX SDP 8.0 documentation](https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.prog/topic/make_convent_qtargets.mk.html)

## QBD306 — module installs into the wrong class of directory

**Severity:** warning · **Tags:** install

Binaries and libraries have different default destinations; mixing them leaves an unbootable image or an unlinkable library.

Not this:

```make
INSTALLDIR=usr/lib        # for an executable
```
This:

```make
INSTALLDIR=usr/bin
```
[QNX SDP 8.0 documentation](https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.prog/topic/make_convent_qtargets.mk.html)

## QBD307 — endian variant on a fixed-endian CPU

**Severity:** warning · **Tags:** variant

x86/x86_64 have no bi-endian mode; an le/be variant suffix makes qcc look for a processor name that the toolchain does not ship.

Not this:

```make
nto/x86_64/o.le/          # x86 has no bi-endian mode
```
This:

```make
nto/x86_64/o/
```
[QNX SDP 8.0 documentation](https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.prog/topic/make_convent_DISTINGUISHEDGENTLEMAN.html)

## QBD308 — variant classes differ between CPUs

**Severity:** info · **Tags:** variant

A project that ships a shared and a static library for one CPU usually ships both for the others; a gap shows up later as a link failure.

[QNX SDP 8.0 documentation](https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.prog/topic/make_convent.html)

## QBD401 — library dependency cycle between projects

**Severity:** error · **Tags:** link

Two projects that each link the other can never build in one pass.

Not this:

```make
alpha links beta; beta links alpha
```
This:

```make
move the shared code into a third project both link
```
[QNX SDP 8.0 documentation](https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.prog/topic/make_convent.html)

## QBD402 — library is recursed after the module that links it

**Severity:** warning · **Tags:** link

recurse.mk builds subdirectories in sorted order (EARLY_DIRS first, LATE_DIRS last).  Linking a library that a later directory builds fails on a clean tree unless the library is already staged.

Not this:

```make
product/Makefile: include recurse.mk
  agent_telemetry/   (links sensor_bus)
  sensor_bus/        (builds it)
```
This:

```make
# product/Makefile
EARLY_DIRS=sensor_bus

include recurse.mk
```
[QNX SDP 8.0 documentation](https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.prog/topic/make_convent_PARTIAL.html)

## QBD403 — in-tree library exists but not for this target

**Severity:** error · **Tags:** link

The library stem matches a module in the tree, but that module is not built for this CPU, so the linker cannot resolve it.

Not this:

```make
agent_telemetry/nto/aarch64le/ links sensor_bus, built only for x86_64
```
This:

```make
add an aarch64le variant of sensor_bus
```
[QNX SDP 8.0 documentation](https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.prog/topic/make_convent.html)

## QBD404 — library stem is produced by more than one module

**Severity:** warning · **Tags:** link

With two in-tree producers the link picks whichever directory the toolchain searches first, which is rarely what the author meant.

Not this:

```make
two projects both set NAME=util
```
This:

```make
one producer per stem, or rename one library
```
[QNX SDP 8.0 documentation](https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.prog/topic/make_convent_qrules.mk.html)

## QBD405 — LIBPREF/LIBPOST names a library that is never linked

**Severity:** warning · **Tags:** link

LIBPREF_<stem>/LIBPOST_<stem> only apply to a stem listed in LIBS; a typo silently drops the static-link options.

Not this:

```make
LIBPREF_m=-Bstatic
LIBS+=screen
```
This:

```make
LIBPREF_m=-Bstatic
LIBS+=screen m
```
[QNX SDP 8.0 documentation](https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.prog/topic/make_convent_qrules.mk.html)
