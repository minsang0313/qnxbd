# Changelog

## 1.0.0 — 2026-12-08

First release, written for the QNX Global Hackathon (Developer Tooling & Host
Tools).

- Tree model for the QNX SDP 8.0 recursive Makefile conventions: projects,
  variant directories, level inference (including squashed `addvariant`
  directories), variant kinds, `INSTALLDIR`/`USEFILE` defaults, source
  discovery, recursion order (`EARLY_DIRS`, `LATE_DIRS`, `Makefile.dnm`) and
  cross-project library edges.
- GNU make subset evaluator: variable flavours, `?=`/`+=`, conditionals,
  `define`/`endef`, includes with cycle detection, substitution references and
  30 functions. `$(shell ...)` is never executed.
- 31 rules, each citing its QNX documentation page.
- Three mechanical fixes with diff-first application (`fix --apply`).
- Reporters: text, JSON (`qnxbd.report/1`), SARIF 2.1.0, and a standalone HTML
  report with a variant matrix and an SVG dependency graph.
- `qnxbd init` generator whose output scans clean.
- 99 unit tests and a public-corpus checker (`tools/corpus_check.py`).
