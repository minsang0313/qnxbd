"""Command line interface for qnxbd."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import List, Optional, Sequence

from . import __version__
from .fixer import apply as apply_fixes
from .graph import to_dot, to_mermaid, to_svg
from .initgen import plan as init_plan
from .model import build_tree
from .reports import (
    render_html,
    render_json,
    render_sarif,
    render_text,
    summary,
)
from .rules import RULE_BY_ID, RULES, SEVERITY_ORDER, run_rules

PROG = "qnxbd"
FAIL_LEVELS = ("error", "warning", "info", "never")


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    handler = {
        "scan": cmd_scan,
        "report": cmd_report,
        "graph": cmd_graph,
        "rules": cmd_rules,
        "explain": cmd_explain,
        "fix": cmd_fix,
        "matrix": cmd_matrix,
        "init": cmd_init,
        "version": cmd_version,
    }[args.command]
    try:
        return handler(args)
    except KeyboardInterrupt:
        return 130
    except FileNotFoundError as exc:
        print(f"{PROG}: {exc}", file=sys.stderr)
        return 2


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog=PROG,
        description=("qnxbd audits QNX SDP 8.0 recursive Makefile trees: it "
                     "rebuilds the project/variant model, checks the conventions "
                     "the common makefiles rely on, and reports what a cross "
                     "build would hit."),
    )
    parser.add_argument("--version", action="version", version=f"{PROG} {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    scan = sub.add_parser("scan", help="analyse a source tree")
    _add_tree_args(scan)
    scan.add_argument("--format", choices=("text", "json", "sarif"),
                      default="text", help="output format (default: text)")
    scan.add_argument("--color", choices=("auto", "always", "never"), default="auto")
    scan.add_argument("--fail-on", choices=FAIL_LEVELS, default="error",
                      help="exit 1 when a finding at this level or worse exists "
                           "(default: error)")
    scan.add_argument("--min-severity", choices=("error", "warning", "info"),
                      default="info", help="hide findings below this level")
    scan.add_argument("--rule", action="append", dest="rules",
                      help="run only these rule ids (repeatable)")
    scan.add_argument("--skip", action="append", default=[],
                      help="skip a rule id (repeatable)")
    scan.add_argument("--no-hints", action="store_true", help="hide hints in text output")
    scan.add_argument("-o", "--output", help="write the report to a file")

    report = sub.add_parser("report", help="write a standalone HTML report")
    _add_tree_args(report)
    report.add_argument("-o", "--output", default="qnxbd-report.html")
    report.add_argument("--fail-on", choices=FAIL_LEVELS, default="never")

    graph = sub.add_parser("graph", help="print the library dependency graph")
    _add_tree_args(graph)
    graph.add_argument("--format", choices=("dot", "mermaid", "svg", "json"),
                       default="dot")
    graph.add_argument("-o", "--output")

    rules = sub.add_parser("rules", help="list every rule")
    rules.add_argument("--format", choices=("text", "json"), default="text")
    rules.add_argument("--tag", help="only rules with this tag")

    explain = sub.add_parser("explain", help="explain one rule")
    explain.add_argument("rule_id")

    fix = sub.add_parser("fix", help="apply or preview safe fixes")
    _add_tree_args(fix)
    fix.add_argument("--apply", action="store_true",
                     help="write the changes (default: print a diff)")
    fix.add_argument("--rule", action="append", dest="rules")

    matrix = sub.add_parser("matrix", help="print the variant matrix")
    _add_tree_args(matrix)
    matrix.add_argument("--format", choices=("text", "json"), default="text")

    init = sub.add_parser("init", help="generate a QNX-style project tree")
    init.add_argument("name", help="project (image) name")
    init.add_argument("--dir", default=None, help="where to create it (default: ./<name>)")
    init.add_argument("--kind", choices=("exe", "lib"), default="exe")
    init.add_argument("--platform", action="append", dest="platforms",
                      help="CPU to build for, repeatable (default: aarch64le, x86_64)")
    init.add_argument("--variant", action="append", dest="variants",
                      help="variant directory, repeatable (default: o, or a and so)")
    init.add_argument("--os", default="nto", help="OS level name (default: nto)")
    init.add_argument("--description", default="")
    init.add_argument("--force", action="store_true", help="overwrite existing files")

    sub.add_parser("version", help="print the version")
    return parser


def _add_tree_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("path", nargs="?", default=".", help="tree to analyse")


# ---------------------------------------------------------------------------
# Commands
# ---------------------------------------------------------------------------


def _load(args) -> tuple:
    root = Path(args.path).resolve()
    if not root.exists():
        raise FileNotFoundError(f"no such directory: {root}")
    tree = build_tree(root)
    diagnostics = run_rules(tree, root, only=getattr(args, "rules", None),
                            skip=getattr(args, "skip", []))
    minimum = getattr(args, "min_severity", "info")
    diagnostics = [d for d in diagnostics
                   if SEVERITY_ORDER[d.severity] <= SEVERITY_ORDER[minimum]]
    return tree, diagnostics, root


def cmd_scan(args) -> int:
    tree, diagnostics, root = _load(args)
    if args.format == "json":
        text = render_json(tree, diagnostics)
    elif args.format == "sarif":
        text = render_sarif(tree, diagnostics)
    else:
        colour = args.color == "always" or (args.color == "auto" and sys.stdout.isatty())
        label = args.path if str(args.path) not in (".", "") else "."
        text = render_text(tree, diagnostics, root, colour=colour,
                           show_hints=not args.no_hints, label=label)
    if args.output:
        Path(args.output).write_text(text + "\n", encoding="utf-8")
        print(f"{PROG}: wrote {args.output}")
    else:
        print(text)
    return _exit_code(diagnostics, args.fail_on)


def cmd_report(args) -> int:
    tree, diagnostics, root = _load(args)
    html = render_html(tree, diagnostics, root)
    Path(args.output).write_text(html, encoding="utf-8")
    info = summary(diagnostics, tree)
    print(f"{PROG}: {args.output} — {info['errors']} errors, "
          f"{info['warnings']} warnings, {info['infos']} info")
    return _exit_code(diagnostics, args.fail_on)


def cmd_graph(args) -> int:
    tree, diagnostics, root = _load(args)
    if args.format == "dot":
        text = to_dot(tree)
    elif args.format == "mermaid":
        text = to_mermaid(tree)
    elif args.format == "svg":
        text = to_svg(tree)
    else:
        from .graph import to_json
        text = json.dumps(to_json(tree), indent=2)
    if args.output:
        Path(args.output).write_text(text + "\n", encoding="utf-8")
        print(f"{PROG}: wrote {args.output}")
    else:
        print(text)
    return 0


def cmd_rules(args) -> int:
    rules = [r for r in RULES if not args.tag or args.tag in r.tags]
    if args.format == "json":
        print(json.dumps([
            {"id": r.id, "title": r.title, "severity": r.severity,
             "summary": r.summary, "doc": r.doc, "tags": list(r.tags),
             "fixable": r.fixable}
            for r in rules], indent=2, ensure_ascii=False))
        return 0
    for r in rules:
        print(f"{r.id}  {r.severity:<7} {r.title}{'  [fixable]' if r.fixable else ''}")
    print(f"\n{len(rules)} rules")
    return 0


def cmd_explain(args) -> int:
    rule = RULE_BY_ID.get(args.rule_id.upper()) or RULE_BY_ID.get(args.rule_id)
    if rule is None:
        print(f"{PROG}: unknown rule {args.rule_id}", file=sys.stderr)
        return 2
    print(f"{rule.id}  {rule.title}")
    print(f"severity: {rule.severity}   tags: {', '.join(rule.tags) or '-'}"
          f"{'   fixable' if rule.fixable else ''}")
    print()
    print(_wrap_paragraph(rule.summary))
    print()
    print(f"documentation: {rule.doc}")
    return 0


def _wrap_paragraph(text: str, width: int = 78) -> str:
    words, lines, current = text.split(), [], ""
    for word in words:
        if not current:
            current = word
        elif len(current) + 1 + len(word) <= width:
            current += " " + word
        else:
            lines.append(current)
            current = word
    if current:
        lines.append(current)
    return "\n".join(lines)


def cmd_fix(args) -> int:
    tree, diagnostics, root = _load(args)
    fixable = [d for d in diagnostics if d.fix]
    if not fixable:
        print(f"{PROG}: nothing to fix ({len(diagnostics)} findings, none fixable)")
        return 0
    results = apply_fixes(fixable, root, write=args.apply)
    seen = set()
    for result in results:
        if result.diff and result.diff not in seen:
            seen.add(result.diff)
            print(result.diff, end="" if result.diff.endswith("\n") else "\n")
    if args.apply:
        print(f"{PROG}: applied fixes in {len({r.path for r in results})} files")
        print(f"{PROG}: re-run `{PROG} scan` to confirm")
        return 0
    print(f"{PROG}: {len(fixable)} fixes available; re-run with --apply to write them")
    return 0


def cmd_matrix(args) -> int:
    tree, diagnostics, root = _load(args)
    if args.format == "json":
        payload = [
            {"project": p.rel, "name": p.name,
             "modules": [{"variant": m.variant.key if m.variant else "",
                          "kind": m.kind, "installdir": m.install_dir}
                         for m in p.modules]}
            for p in tree.projects]
        print(json.dumps(payload, indent=2, ensure_ascii=False))
        return 0
    keys: List[str] = sorted({m.variant.key for m in tree.modules if m.variant})
    if not keys:
        print(f"{PROG}: no variants found under {root}")
        return 0
    width = max(len(p.rel) for p in tree.projects) if tree.projects else 10
    width = max(width, 12)
    print(" " * (width + 2) + "  ".join(k.ljust(18) for k in keys))
    for project in tree.projects:
        cells = []
        for key in keys:
            mods = [m for m in project.modules if m.variant and m.variant.key == key]
            cells.append((",".join(m.kind for m in mods) or "-").ljust(18))
        print(project.rel.ljust(width) + "  " + "  ".join(cells))
    return 0


def cmd_init(args) -> int:
    directory = Path(args.dir).resolve() if args.dir else Path.cwd() / args.name
    platforms = args.platforms or ["aarch64le", "x86_64"]
    plan = init_plan(args.name, directory, kind=args.kind,
                     platforms=platforms, variants=args.variants,
                     description=args.description, os_name=args.os)
    conflicts = plan.conflicts()
    if conflicts and not args.force:
        print(f"{PROG}: refusing to overwrite {len(conflicts)} existing file(s):",
              file=sys.stderr)
        for path in conflicts:
            print(f"  {path}", file=sys.stderr)
        print("Re-run with --force to overwrite.", file=sys.stderr)
        return 2
    created = plan.write(force=args.force)
    for path in created:
        print(f"  created {path}")
    print(f"{PROG}: {len(created)} files in {directory}")
    print(f"{PROG}: next — `{PROG} scan {directory}`")
    return 0


def cmd_version(args) -> int:
    print(f"{PROG} {__version__}")
    return 0


def _exit_code(diagnostics, fail_on: str) -> int:
    if fail_on == "never":
        return 0
    threshold = SEVERITY_ORDER[fail_on]
    return 1 if any(SEVERITY_ORDER[d.severity] <= threshold for d in diagnostics) else 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
