"""Dependency graphs: DOT, Mermaid and a self-contained SVG for reports."""

from __future__ import annotations

import html
from dataclasses import dataclass
from typing import Dict, List, Tuple

from .model import Tree, compatible, lib_edges

KIND_COLOURS = {
    "exe": "#4fc3f7",
    "static": "#ffb74d",
    "shared": "#ba68c8",
    "shared-objects": "#81c784",
}


@dataclass
class GraphNode:
    id: str
    label: str
    project: str
    kind: str
    cpu: str


@dataclass
class GraphEdge:
    source: str
    target: str
    stem: str
    compatible: bool


def build_graph(tree: Tree) -> Tuple[List[GraphNode], List[GraphEdge]]:
    nodes: Dict[str, GraphNode] = {}
    for module in tree.modules:
        nodes[module.rel] = GraphNode(
            id=module.rel,
            label=module.name,
            project=module.project.rel,
            kind=module.kind,
            cpu="" if module.variant is None else module.variant.cpu,
        )
    edges: List[GraphEdge] = []
    # One arrow per (consumer, library).  Prefer a producer that is built for
    # the same CPU; a dashed arrow is drawn only when no such producer exists.
    best: Dict[Tuple[str, str], GraphEdge] = {}
    for consumer, producer, stem in lib_edges(tree):
        if consumer.rel not in nodes or producer.rel not in nodes:
            continue
        ok = compatible(consumer, producer)
        key = (consumer.rel, stem)
        current = best.get(key)
        if current is None or (ok and not current.compatible):
            best[key] = GraphEdge(consumer.rel, producer.rel, stem, ok)
    edges = sorted(best.values(), key=lambda e: (e.source, e.stem))
    return list(nodes.values()), edges


def to_dot(tree: Tree) -> str:
    nodes, edges = build_graph(tree)
    out = ["digraph qnxbuild {", '  rankdir=LR;',
           '  node [shape=box, style="rounded,filled", fontname="Helvetica", '
           'fillcolor="#eef3f8", color="#9db4c8"];',
           '  edge [color="#5b7285"];']
    projects: Dict[str, List[GraphNode]] = {}
    for node in nodes:
        projects.setdefault(node.project, []).append(node)
    for index, (project, group) in enumerate(sorted(projects.items())):
        out.append(f'  subgraph cluster_{index} {{')
        out.append(f'    label="{_dot_escape(project)}"; color="#c9d6e2";')
        for node in group:
            label = f"{node.label}\\n{node.kind}"
            out.append(f'    "{_dot_escape(node.id)}" [label="{label}"];')
        out.append("  }")
    for edge in edges:
        style = "" if edge.compatible else ', style=dashed, color="#c62828"'
        out.append(f'  "{_dot_escape(edge.source)}" -> "{_dot_escape(edge.target)}" '
                   f'[label="{_dot_escape(edge.stem)}"{style}];')
    out.append("}")
    return "\n".join(out)


def _dot_escape(text: str) -> str:
    return text.replace('"', '\\"')


def to_mermaid(tree: Tree) -> str:
    nodes, edges = build_graph(tree)
    lines = ["graph LR"]
    for node in nodes:
        safe = _mermaid_id(node.id)
        lines.append(f'  {safe}["{node.label} ({node.kind})"]')
    for edge in edges:
        if edge.compatible:
            lines.append(f"  {_mermaid_id(edge.source)} -->|{edge.stem}| "
                         f"{_mermaid_id(edge.target)}")
        else:
            lines.append(f"  {_mermaid_id(edge.source)} -.->|{edge.stem}| "
                         f"{_mermaid_id(edge.target)}")
    return "\n".join(lines)


def _mermaid_id(path: str) -> str:
    return "n" + "".join(ch if ch.isalnum() else "_" for ch in path)


def to_json(tree: Tree) -> Dict[str, object]:
    nodes, edges = build_graph(tree)
    return {
        "nodes": [node.__dict__ for node in nodes],
        "edges": [edge.__dict__ for edge in edges],
    }


def to_svg(tree: Tree, width: int = 900) -> str:
    """A deterministic left-to-right layout, one column per project."""
    nodes, edges = build_graph(tree)
    if not nodes:
        return '<svg xmlns="http://www.w3.org/2000/svg" width="400" height="60"></svg>'
    projects: Dict[str, List[GraphNode]] = {}
    for node in nodes:
        projects.setdefault(node.project, []).append(node)
    ordered = sorted(projects.items())
    col_width = 230
    row_height = 74
    padding = 24
    height = max(len(group) for _, group in ordered) * row_height + padding * 2 + 40
    width = max(width, len(ordered) * col_width + padding * 2)
    pos: Dict[str, Tuple[int, int]] = {}
    for col, (_, group) in enumerate(ordered):
        for row, node in enumerate(sorted(group, key=lambda n: (n.kind, n.label))):
            pos[node.id] = (padding + col * col_width + col_width // 2,
                            padding + 30 + row * row_height)
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" '
        'font-family="Helvetica, Arial, sans-serif" font-size="11" role="img" '
        'aria-label="library dependency graph">',
        '<defs><marker id="arrow" viewBox="0 0 10 10" refX="9" refY="5" '
        'markerWidth="6" markerHeight="6" orient="auto-start-reverse">'
        '<path d="M 0 0 L 10 5 L 0 10 z" fill="#7d8fa1"/></marker>'
        '<marker id="arrow-bad" viewBox="0 0 10 10" refX="9" refY="5" '
        'markerWidth="6" markerHeight="6" orient="auto-start-reverse">'
        '<path d="M 0 0 L 10 5 L 0 10 z" fill="#e57373"/></marker></defs>',
    ]
    for col, (project, group) in enumerate(ordered):
        x = padding + col * col_width
        top = padding
        h = len(group) * row_height
        parts.append(f'<rect x="{x}" y="{top}" width="{col_width - 14}" height="{h}" '
                     'rx="8" fill="#151d26" stroke="#243244"/>')
        parts.append(f'<text x="{x + 10}" y="{top - 6}" fill="#7f93a8" '
                     f'font-size="10">{html.escape(project)}</text>')
    for edge in edges:
        sx, sy = pos[edge.source]
        tx, ty = pos[edge.target]
        x1, y1 = sx + 78, sy
        x2, y2 = tx - 78, ty
        if x2 < x1:
            x2 = tx + 78
        mid = (x1 + x2) / 2
        colour = "#7d8fa1" if edge.compatible else "#e57373"
        dash = "" if edge.compatible else ' stroke-dasharray="4 3"'
        marker = "arrow" if edge.compatible else "arrow-bad"
        parts.append(
            f'<path d="M {x1} {y1} C {mid} {y1}, {mid} {y2}, {x2} {y2}" '
            f'fill="none" stroke="{colour}" stroke-width="1.4"{dash} '
            f'marker-end="url(#{marker})" opacity="0.75"/>')
    for node in nodes:
        x, y = pos[node.id]
        colour = KIND_COLOURS.get(node.kind, "#90a4ae")
        parts.append(f'<rect x="{x - 78}" y="{y - 20}" width="156" height="40" rx="6" '
                     f'fill="#1d2836" stroke="{colour}" stroke-width="1.2"/>')
        parts.append(f'<text x="{x - 70}" y="{y - 4}" fill="#e6edf3" '
                     f'font-size="12">{html.escape(node.label)}</text>')
        parts.append(f'<text x="{x - 70}" y="{y + 12}" fill="#8899ab" '
                     f'font-size="10">{html.escape(node.kind)}'
                     f'{" · " + html.escape(node.cpu) if node.cpu else ""}</text>')
    parts.append("</svg>")
    return "\n".join(p for p in parts if p)
