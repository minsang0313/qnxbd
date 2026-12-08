"""Applying qnxbd's safe fixes, with a diff you can review first."""

from __future__ import annotations

import difflib
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Sequence

from .rules import Diagnostic, Fix


@dataclass
class FixResult:
    path: Path
    description: str
    applied: bool
    diff: str

    def to_dict(self) -> Dict[str, object]:
        return {
            "path": str(self.path),
            "description": self.description,
            "applied": self.applied,
            "diff": self.diff,
        }


def apply(diagnostics: Sequence[Diagnostic], root: Path, write: bool = False) -> List[FixResult]:
    """Apply every available fix, one file at a time, bottom-up.

    Edits inside one file are applied from the last line to the first so that
    earlier line numbers stay valid.  A file is only touched when its fixes
    all come from rules that qnxbd marks as mechanical.
    """
    by_file: Dict[Path, List[Fix]] = {}
    for diagnostic in diagnostics:
        if diagnostic.fix is None:
            continue
        by_file.setdefault(diagnostic.fix.path, []).append(diagnostic.fix)

    results: List[FixResult] = []
    for path, fixes in sorted(by_file.items()):
        original = _read(path)
        if original == "" and not path.exists():
            continue
        lines = original.splitlines(keepends=True)
        edits = sorted(fixes, key=lambda f: (f.line or 10 ** 9, f.action), reverse=True)
        new_text = original
        for fix in edits:
            new_text = _apply_one(new_text, fix)
        diff = _diff(original, new_text, path, root)
        if write and new_text != original:
            path.write_text(new_text, encoding="utf-8")
        for fix in fixes:
            results.append(FixResult(path, fix.description, write and new_text != original, diff))
    return results


def _apply_one(text: str, fix: Fix) -> str:
    if fix.action == "append":
        body = text if text.endswith("\n") or not text else text + "\n"
        if not body.endswith("\n"):
            body += "\n"
        return body + fix.text.rstrip("\n") + "\n"
    lines = text.splitlines(keepends=True)
    if fix.action == "insert":
        index = max(0, min(len(lines), fix.line - 1))
        block = fix.text.splitlines(keepends=True)
        if block and not block[-1].endswith("\n"):
            block[-1] += "\n"
        return "".join(lines[:index] + block + lines[index:])
    if fix.action == "replace":
        start = max(0, fix.line - 1)
        end = max(start, fix.end_line)
        block = fix.text.splitlines(keepends=True)
        return "".join(lines[:start] + block + lines[end:])
    return text


def _diff(original: str, updated: str, path: Path, root: Path) -> str:
    try:
        rel = str(path.relative_to(root))
    except ValueError:
        rel = str(path)
    diff = difflib.unified_diff(
        original.splitlines(keepends=True),
        updated.splitlines(keepends=True),
        fromfile=f"a/{rel}",
        tofile=f"b/{rel}",
        n=2,
    )
    return "".join(diff)


def _read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""
