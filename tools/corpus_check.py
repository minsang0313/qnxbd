#!/usr/bin/env python3
"""Scan public QNX sample projects so qnxbd is measured on trees it did not write.

The projects come from QNX's own public GitLab group (gitlab.com/qnx/projects).
Each archive is downloaded through the GitLab API, extracted to a temporary
directory, scanned, and the finding counts are printed as a table.  Only the
Python standard library is used.

    python tools/corpus_check.py            # all projects below
    python tools/corpus_check.py --json out.json
"""

from __future__ import annotations

import argparse
import io
import json
import sys
import tempfile
import urllib.request
import zipfile
from pathlib import Path
from typing import Dict, List

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from qnxbd.model import build_tree  # noqa: E402
from qnxbd.rules import run_rules  # noqa: E402

API = "https://gitlab.com/api/v4/projects/{pid}/repository/archive.zip"

#: Public projects from gitlab.com/qnx/projects that use the recursive
#: Makefile tree (the others are plain hand-written Makefiles).
PROJECTS = [
    (68000499, "rpi-thermal"),
    (67999217, "rpi-gpio"),
    (68569519, "shim-demo"),
    (68000566, "rpi-mailbox"),
    (69299983, "rainbow-hat-qnx"),
    (73472640, "object-avoidance-rover"),
]


def fetch(pid: int) -> bytes:
    request = urllib.request.Request(API.format(pid=pid),
                                     headers={"User-Agent": "qnxbd-corpus-check"})
    with urllib.request.urlopen(request, timeout=120) as response:
        return response.read()


def scan_archive(data: bytes, workdir: Path) -> Dict[str, object]:
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        archive.extractall(workdir)
    roots = [p for p in workdir.iterdir() if p.is_dir()]
    root = roots[0] if roots else workdir
    tree = build_tree(root)
    diagnostics = run_rules(tree, root)
    counts = {"error": 0, "warning": 0, "info": 0}
    for diagnostic in diagnostics:
        counts[diagnostic.severity] += 1
    return {
        "projects": len(tree.projects),
        "modules": len(tree.modules),
        "variants": len(tree.variants()),
        "plain_makefiles": len(tree.plain_makefiles),
        "errors": counts["error"],
        "warnings": counts["warning"],
        "infos": counts["info"],
        "findings": [
            {"rule": d.rule_id, "severity": d.severity, "message": d.message,
             "file": str(d.path), "line": d.line}
            for d in diagnostics
        ],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", help="write the full result as JSON here")
    args = parser.parse_args()

    results: Dict[str, Dict[str, object]] = {}
    header = f"{'project':<24} {'projects':>8} {'modules':>7} {'variants':>8} " \
             f"{'errors':>6} {'warnings':>8} {'info':>4}"
    print(header)
    print("-" * len(header))
    for pid, name in PROJECTS:
        try:
            data = fetch(pid)
        except Exception as exc:                       # network problems
            print(f"{name:<24} fetch failed: {exc}")
            continue
        with tempfile.TemporaryDirectory() as tmp:
            result = scan_archive(data, Path(tmp))
        results[name] = result
        print(f"{name:<24} {result['projects']:>8} {result['modules']:>7} "
              f"{result['variants']:>8} {result['errors']:>6} "
              f"{result['warnings']:>8} {result['infos']:>4}")
    if args.json:
        Path(args.json).write_text(json.dumps(results, indent=2), encoding="utf-8")
        print(f"\nwrote {args.json}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
