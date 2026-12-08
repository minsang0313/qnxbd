"""Report writers: terminal text, JSON, SARIF 2.1.0 and a standalone HTML page."""

from __future__ import annotations

import html
import json
import platform
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional, Sequence

from . import __version__
from .graph import to_svg
from .model import Module, Tree
from .rules import RULES, Diagnostic

SCHEMA = "qnxbd.report/1"


# ---------------------------------------------------------------------------
# Summary
# ---------------------------------------------------------------------------


def summary(diagnostics: Sequence[Diagnostic], tree: Tree) -> Dict[str, object]:
    counts = {"error": 0, "warning": 0, "info": 0}
    for diagnostic in diagnostics:
        counts[diagnostic.severity] = counts.get(diagnostic.severity, 0) + 1
    return {
        "errors": counts["error"],
        "warnings": counts["warning"],
        "infos": counts["info"],
        "total": len(diagnostics),
        "projects": len(tree.projects),
        "variants": len(tree.variants()),
        "modules": len(tree.modules),
        "files": len({str(d.path) for d in diagnostics if d.path}),
    }


def report_payload(tree: Tree, diagnostics: Sequence[Diagnostic],
                   extra: Optional[Dict[str, object]] = None) -> Dict[str, object]:
    payload = {
        "schema": SCHEMA,
        "tool": {"name": "qnxbd", "version": __version__},
        "root": str(tree.root),
        "generated": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "summary": summary(diagnostics, tree),
        "projects": [
            {
                "name": project.name,
                "path": project.rel,
                "common": str(project.common_path) if project.common_path else None,
                "modules": [module_summary(m) for m in project.modules],
            }
            for project in tree.projects
        ],
        "variants": [
            {"key": variant.key, "kind": variant.kind, "cpu": variant.cpu,
             "os": variant.os, "variant": variant.variant}
            for variant in sorted(tree.variants(), key=lambda v: v.key)
        ],
        "diagnostics": [d.to_dict() for d in diagnostics],
    }
    if extra:
        payload.update(extra)
    return payload


def module_summary(module: Module) -> Dict[str, object]:
    return {
        "name": module.name,
        "path": module.rel,
        "kind": module.kind,
        "os": module.variant.os if module.variant else "",
        "cpu": module.variant.cpu if module.variant else "",
        "variant": module.variant.variant if module.variant else "",
        "installdir": module.install_dir,
        "libs": list(module.libs),
        "sources": len(module.sources),
        "order": module.order,
    }


# ---------------------------------------------------------------------------
# Text
# ---------------------------------------------------------------------------


class Palette:
    def __init__(self, enabled: bool) -> None:
        self.enabled = enabled

    def _wrap(self, code: str, text: str) -> str:
        return f"\033[{code}m{text}\033[0m" if self.enabled else text

    def red(self, t: str) -> str: return self._wrap("31;1", t)
    def yellow(self, t: str) -> str: return self._wrap("33;1", t)
    def blue(self, t: str) -> str: return self._wrap("36", t)
    def dim(self, t: str) -> str: return self._wrap("2", t)
    def bold(self, t: str) -> str: return self._wrap("1", t)
    def green(self, t: str) -> str: return self._wrap("32;1", t)


SEVERITY_LABEL = {"error": "error", "warning": "warn ", "info": "info "}


def render_text(tree: Tree, diagnostics: Sequence[Diagnostic], root: Path,
                colour: bool = False, show_hints: bool = True,
                label: Optional[str] = None) -> str:
    p = Palette(colour)
    info = summary(diagnostics, tree)
    lines: List[str] = []
    lines.append(p.bold(f"qnxbd {__version__}") + p.dim("  QNX buildfile doctor"))
    lines.append(p.dim(f"scanning {label or root}"))
    lines.append(
        f"{info['projects']} projects · {info['modules']} variant modules · "
        f"{info['variants']} variants")
    if not tree.projects and tree.plain_makefiles:
        lines.append(p.dim(
            f"note: {len(tree.plain_makefiles)} plain Makefile(s), no QNX "
            "recursive Makefile project — nothing to check."))
    lines.append("")

    if not diagnostics:
        lines.append(p.green("no findings") + " — the tree follows the QNX "
                     "recursive Makefile conventions.")
        return "\n".join(lines)

    current_file: Optional[str] = None
    for diagnostic in diagnostics:
        location = ""
        if diagnostic.path:
            try:
                rel = diagnostic.path.relative_to(root)
            except ValueError:
                rel = diagnostic.path
            location = str(rel)
            if diagnostic.line:
                location += f":{diagnostic.line}"
        if location != current_file:
            if lines and lines[-1] != "":
                lines.append("")
            lines.append(p.bold(location or "(tree)"))
            current_file = location
        colour_fn = {"error": p.red, "warning": p.yellow, "info": p.blue}[diagnostic.severity]
        head = f"  {colour_fn(SEVERITY_LABEL[diagnostic.severity])}  {diagnostic.rule_id}"
        lines.append(f"{head}  {diagnostic.message}")
        if show_hints and diagnostic.hint:
            for hint_line in _wrap(diagnostic.hint, 74):
                lines.append(p.dim(f"           {hint_line}"))
        if diagnostic.fix:
            lines.append(p.dim(f"           fix: {diagnostic.fix.description}"))
    lines.append("")
    parts = []
    if info["errors"]:
        parts.append(p.red(f"{info['errors']} error" + ("s" if info["errors"] != 1 else "")))
    if info["warnings"]:
        parts.append(p.yellow(f"{info['warnings']} warning" + ("s" if info["warnings"] != 1 else "")))
    if info["infos"]:
        parts.append(p.blue(f"{info['infos']} info"))
    lines.append(" · ".join(parts) + p.dim(f"  ({info['files']} files)"))
    return "\n".join(lines)


def _wrap(text: str, width: int) -> List[str]:
    words = text.split()
    lines: List[str] = []
    current = ""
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
    return lines


# ---------------------------------------------------------------------------
# JSON / SARIF
# ---------------------------------------------------------------------------


def render_json(tree: Tree, diagnostics: Sequence[Diagnostic],
                extra: Optional[Dict[str, object]] = None) -> str:
    return json.dumps(report_payload(tree, diagnostics, extra), indent=2,
                      ensure_ascii=False)


def render_sarif(tree: Tree, diagnostics: Sequence[Diagnostic]) -> str:
    used = sorted({d.rule_id for d in diagnostics})
    rules = []
    for rule_id in used:
        meta = next(r for r in RULES if r.id == rule_id)
        rules.append({
            "id": meta.id,
            "name": meta.title,
            "shortDescription": {"text": meta.title},
            "fullDescription": {"text": meta.summary},
            "helpUri": meta.doc,
            "defaultConfiguration": {"level": _sarif_level(meta.severity)},
            "properties": {"tags": list(meta.tags)},
        })
    results = []
    for diagnostic in diagnostics:
        location = {}
        if diagnostic.path:
            location = {
                "physicalLocation": {
                    "artifactLocation": {"uri": _sarif_uri(diagnostic.path, tree.root)},
                    "region": {"startLine": max(1, diagnostic.line)},
                }
            }
        results.append({
            "ruleId": diagnostic.rule_id,
            "level": _sarif_level(diagnostic.severity),
            "message": {"text": diagnostic.message},
            "locations": [location] if location else [],
        })
    payload = {
        "$schema": "https://json.schemastore.org/sarif-2.1.0.json",
        "version": "2.1.0",
        "runs": [{
            "tool": {"driver": {
                "name": "qnxbd",
                "informationUri": "https://github.com/",
                "version": __version__,
                "rules": rules,
            }},
            "originalUriBaseIds": {"ROOTPATH": {"uri": tree.root.as_uri() + "/"}},
            "results": results,
        }],
    }
    return json.dumps(payload, indent=2, ensure_ascii=False)


def _sarif_level(severity: str) -> str:
    return {"error": "error", "warning": "warning", "info": "note"}[severity]


def _sarif_uri(path: Path, root: Path) -> str:
    try:
        return str(path.relative_to(root)).replace("\\", "/")
    except ValueError:
        return path.as_uri()


# ---------------------------------------------------------------------------
# HTML
# ---------------------------------------------------------------------------


def render_html(tree: Tree, diagnostics: Sequence[Diagnostic], root: Path) -> str:
    payload = report_payload(tree, diagnostics)
    data = json.dumps(payload, ensure_ascii=False).replace("</", "<\\/")
    svg = to_svg(tree)
    rule_rows = "\n".join(
        f'<tr><td class="mono">{r.id}</td><td>{html.escape(r.title)}</td>'
        f'<td><span class="badge {r.severity}">{r.severity}</span></td>'
        f'<td class="dim">{html.escape(r.summary)}</td></tr>'
        for r in RULES)
    matrix = _matrix_table(tree)
    info = payload["summary"]
    return _TEMPLATE.format(
        version=__version__,
        root=html.escape(str(root)),
        generated=html.escape(str(payload["generated"]).replace("T", " ")
                              .replace("+00:00", " UTC")),
        errors=info["errors"], warnings=info["warnings"], infos=info["infos"],
        projects=info["projects"], variants=info["variants"],
        modules=info["modules"], files=info["files"],
        data=data, svg=svg, matrix=matrix, rule_rows=rule_rows,
        findings=_finding_cards(diagnostics, root),
        python=platform.python_version(),
    )


def _matrix_table(tree: Tree) -> str:
    projects = sorted(tree.projects, key=lambda p: p.rel)
    if not projects:
        return '<p class="dim">No projects found.</p>'
    keys: List[str] = sorted({m.variant.key for m in tree.modules if m.variant})
    if not keys:
        return '<p class="dim">No variants found.</p>'
    head = "".join(f"<th>{html.escape(k)}</th>" for k in keys)
    rows = []
    for project in projects:
        cells = []
        for key in keys:
            mods = [m for m in project.modules
                    if m.variant and m.variant.key == key]
            if not mods:
                cells.append('<td class="cell-empty">·</td>')
                continue
            badges = " ".join(
                f'<span class="kind {m.kind}">{html.escape(m.kind)}</span>'
                for m in mods)
            cells.append(f'<td class="cell-full">{badges}</td>')
        rows.append(f'<tr><th class="rowhead">{html.escape(project.rel)}</th>'
                    + "".join(cells) + "</tr>")
    return (f'<table class="matrix"><thead><tr><th></th>{head}</tr></thead>'
            f'<tbody>{"".join(rows)}</tbody></table>')



def _finding_cards(diagnostics: Sequence[Diagnostic], root: Path) -> str:
    """Server-rendered findings, so the page reads without JavaScript too."""
    if not diagnostics:
        return '<div class="empty">No findings — the tree follows the QNX conventions.</div>'
    cards = []
    for diagnostic in diagnostics:
        if diagnostic.path:
            try:
                location = str(diagnostic.path.relative_to(root))
            except ValueError:
                location = str(diagnostic.path)
            if diagnostic.line:
                location += f":{diagnostic.line}"
        else:
            location = "tree"
        hint = (f'<div class="hint">→ {html.escape(diagnostic.hint)}</div>'
                if diagnostic.hint else "")
        fix = (f'<div class="hint">fix available: {html.escape(diagnostic.fix.description)}</div>'
               if diagnostic.fix else "")
        doc = (f'<div><a href="{html.escape(diagnostic.doc)}" '
               'style="color:#4fc3f7">QNX documentation</a></div>'
               if diagnostic.doc else "")
        cards.append(
            '<div class="finding">'
            '<div class="top">'
            f'<span class="badge {diagnostic.severity}">{diagnostic.severity}</span>'
            f'<span class="rule">{diagnostic.rule_id}</span>'
            f'<span class="msg">{html.escape(diagnostic.message)}</span>'
            f'<span class="loc">{html.escape(location)}</span>'
            '</div>'
            f'<div class="body">{hint}{fix}{doc}</div>'
            '</div>')
    return "\n".join(cards)

_TEMPLATE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>qnxbd report — {root}</title>
<style>
:root {{
  --bg: #0b1016; --panel: #131c26; --panel-2: #18232f; --line: #23313f;
  --text: #e6edf3; --dim: #8ba0b6; --accent: #4fc3f7;
  --error: #ff6b6b; --warning: #ffb454; --info: #67b7ff;
}}
* {{ box-sizing: border-box; }}
body {{ margin: 0; background: var(--bg); color: var(--text);
  font: 14px/1.55 -apple-system, "Segoe UI", Helvetica, Arial, sans-serif; }}
code, .mono {{ font-family: "SFMono-Regular", Menlo, Consolas, monospace; font-size: 12.5px; }}
header {{ padding: 28px 32px 18px; border-bottom: 1px solid var(--line);
  background: linear-gradient(180deg, #101923, var(--bg)); }}
.brand {{ display: flex; align-items: center; gap: 14px; }}
.logo {{ width: 40px; height: 40px; }}
h1 {{ font-size: 22px; margin: 0; letter-spacing: -0.2px; }}
h1 span {{ color: var(--accent); }}
.sub {{ color: var(--dim); font-size: 12.5px; margin-top: 4px; }}
main {{ padding: 24px 32px 60px; max-width: 1180px; margin: 0 auto; }}
.cards {{ display: grid; gap: 12px;
  grid-template-columns: repeat(auto-fit, minmax(120px, 1fr)); margin: 18px 0 26px; }}
.card {{ background: var(--panel); border: 1px solid var(--line); border-radius: 10px;
  padding: 14px 16px; }}
.card .n {{ font-size: 26px; font-weight: 650; letter-spacing: -0.5px; }}
.card .l {{ color: var(--dim); font-size: 11.5px; text-transform: uppercase;
  letter-spacing: .07em; margin-top: 2px; }}
.card.error .n {{ color: var(--error); }}
.card.warning .n {{ color: var(--warning); }}
.card.info .n {{ color: var(--info); }}
.toolbar {{ display: flex; flex-wrap: wrap; gap: 8px; align-items: center; margin: 8px 0 16px; }}
.chip {{ background: var(--panel); border: 1px solid var(--line); color: var(--dim);
  border-radius: 999px; padding: 6px 13px; cursor: pointer; font-size: 12.5px; }}
.chip.on {{ color: #08111a; background: var(--accent); border-color: var(--accent); font-weight: 600; }}
input[type=search] {{ background: var(--panel); border: 1px solid var(--line);
  color: var(--text); border-radius: 8px; padding: 8px 12px; min-width: 260px; }}
table {{ width: 100%; border-collapse: collapse; }}
.finding {{ background: var(--panel); border: 1px solid var(--line); border-radius: 10px;
  margin-bottom: 10px; overflow: hidden; }}
.finding .top {{ display: flex; gap: 12px; align-items: baseline; padding: 12px 14px; }}
.badge {{ font-size: 11px; font-weight: 700; letter-spacing: .06em; text-transform: uppercase;
  padding: 3px 8px; border-radius: 5px; }}
.badge.error {{ background: rgba(255,107,107,.15); color: var(--error); }}
.badge.warning {{ background: rgba(255,180,84,.15); color: var(--warning); }}
.badge.info {{ background: rgba(103,183,255,.15); color: var(--info); }}
.rule {{ color: var(--dim); font-family: monospace; font-size: 12px; }}
.msg {{ flex: 1; }}
.loc {{ color: var(--dim); font-family: monospace; font-size: 12px; white-space: nowrap; }}
.finding .body {{ padding: 0 14px 12px 14px; color: var(--dim); font-size: 12.5px; }}
.finding .body .hint {{ color: #b9cadb; }}
.kind {{ font-size: 10.5px; padding: 2px 6px; border-radius: 4px; border: 1px solid var(--line);
  color: var(--dim); }}
.kind.exe {{ color: #4fc3f7; border-color: rgba(79,195,247,.4); }}
.kind.static {{ color: #ffb74d; border-color: rgba(255,183,77,.4); }}
.kind.shared {{ color: #ba68c8; border-color: rgba(186,104,200,.4); }}
.matrix {{ font-size: 12px; }}
.matrix th, .matrix td {{ border: 1px solid var(--line); padding: 7px 9px; text-align: left; }}
.matrix thead th {{ color: var(--dim); font-weight: 600; font-family: monospace; font-size: 11.5px; }}
.rowhead {{ color: var(--text); font-weight: 500; background: var(--panel); }}
.cell-empty {{ color: #3f5063; text-align: center; }}
section {{ margin-top: 34px; }}
h2 {{ font-size: 15px; letter-spacing: .02em; color: #cfe0f0; margin: 0 0 12px;
  border-left: 3px solid var(--accent); padding-left: 10px; }}
.graph {{ background: #0d151d; border: 1px solid var(--line); border-radius: 10px; padding: 12px; overflow-x: auto; }}
.rules td {{ padding: 8px 10px; border-bottom: 1px solid var(--line); vertical-align: top; font-size: 12.5px; }}
.rules td:first-child {{ color: var(--accent); }}
.dim {{ color: var(--dim); }}
footer {{ color: #55677a; font-size: 11.5px; margin-top: 40px; border-top: 1px solid var(--line);
  padding-top: 14px; }}
.empty {{ color: var(--dim); padding: 18px; text-align: center; background: var(--panel);
  border: 1px dashed var(--line); border-radius: 10px; }}
</style>
</head>
<body>
<header>
  <div class="brand">
    <svg class="logo" viewBox="0 0 64 64" fill="none">
      <rect x="3" y="3" width="58" height="58" rx="14" stroke="#4fc3f7" stroke-width="2.5"/>
      <path d="M21 16v32" stroke="#4fc3f7" stroke-width="3" stroke-linecap="round"/>
      <path d="M21 24h13M21 34h13M21 44h13" stroke="#8ba0b6" stroke-width="2.4" stroke-linecap="round"/>
      <circle cx="38" cy="24" r="3.4" fill="#ffb454"/>
      <circle cx="38" cy="34" r="3.4" fill="#8ba0b6"/>
      <circle cx="38" cy="44" r="3.4" fill="#8ba0b6"/>
    </svg>
    <div>
      <h1>qnxbd <span>report</span></h1>
      <div class="sub">{root} · generated {generated} · qnxbd {version}</div>
    </div>
  </div>
</header>
<main>
  <div class="cards">
    <div class="card error"><div class="n">{errors}</div><div class="l">errors</div></div>
    <div class="card warning"><div class="n">{warnings}</div><div class="l">warnings</div></div>
    <div class="card info"><div class="n">{infos}</div><div class="l">info</div></div>
    <div class="card"><div class="n">{projects}</div><div class="l">projects</div></div>
    <div class="card"><div class="n">{variants}</div><div class="l">variants</div></div>
    <div class="card"><div class="n">{modules}</div><div class="l">modules</div></div>
  </div>

  <h2>Findings</h2>
  <div class="toolbar">
    <button class="chip on" data-filter="all">all</button>
    <button class="chip" data-filter="error">errors</button>
    <button class="chip" data-filter="warning">warnings</button>
    <button class="chip" data-filter="info">info</button>
    <button class="chip" data-filter="fixable">fixable</button>
    <input type="search" id="q" placeholder="filter by rule, file or message">
  </div>
  <div id="findings">{findings}</div>

  <section>
    <h2>Build matrix</h2>
    {matrix}
  </section>

  <section>
    <h2>Library dependency graph</h2>
    <div class="graph">{svg}</div>
    <p class="dim">Arrows point from a consumer to the in-tree library it links.
    Dashed red arrows mark links whose producer is not built for the consumer's CPU.</p>
  </section>

  <section>
    <h2>Rules</h2>
    <table class="rules"><tbody>{rule_rows}</tbody></table>
  </section>

  <footer>Generated by qnxbd {version} on Python {python}. Rule references point to the
  QNX SDP 8.0 Programmer's Guide.</footer>
</main>
<script id="report-data" type="application/json">{data}</script>
<script>
const DATA = JSON.parse(document.getElementById('report-data').textContent);
let filter = 'all';
let query = '';
const host = document.getElementById('findings');

function matches(d) {{
  if (filter === 'fixable' && !d.fix) return false;
  if (filter !== 'all' && filter !== 'fixable' && d.severity !== filter) return false;
  if (!query) return true;
  const hay = [d.rule, d.message, d.file || '', d.hint].join(' ').toLowerCase();
  return hay.includes(query);
}}

function render() {{
  const items = DATA.diagnostics.filter(matches);
  if (!items.length) {{
    host.innerHTML = '<div class="empty">Nothing matches this filter.</div>';
    return;
  }}
  host.innerHTML = items.map(d => {{
    const loc = d.file ? `${{d.file}}${{d.line ? ':' + d.line : ''}}` : 'tree';
    return `<div class="finding">
      <div class="top">
        <span class="badge ${{d.severity}}">${{d.severity}}</span>
        <span class="rule">${{d.rule}}</span>
        <span class="msg">${{escapeHtml(d.message)}}</span>
        <span class="loc">${{escapeHtml(loc)}}</span>
      </div>
      <div class="body">
        ${{d.hint ? `<div class="hint">→ ${{escapeHtml(d.hint)}}</div>` : ''}}
        ${{d.fix ? `<div class="hint">fix available: ${{escapeHtml(d.fix.description)}}</div>` : ''}}
        ${{d.doc ? `<div><a href="${{d.doc}}" style="color:#4fc3f7">QNX documentation</a></div>` : ''}}
      </div>
    </div>`;
  }}).join('');
}}

function escapeHtml(s) {{
  return String(s).replace(/[&<>"']/g, c => ({{'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}})[c]);
}}

document.querySelectorAll('.chip').forEach(chip => {{
  chip.addEventListener('click', () => {{
    document.querySelectorAll('.chip').forEach(c => c.classList.remove('on'));
    chip.classList.add('on');
    filter = chip.dataset.filter;
    render();
  }});
}});
document.getElementById('q').addEventListener('input', e => {{ query = e.target.value.toLowerCase(); render(); }});
// The findings are already rendered server-side; JS only re-renders on change.
</script>
</body>
</html>
"""
