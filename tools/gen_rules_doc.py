#!/usr/bin/env python3
"""Generate docs/rules.md from the rule registry.

Run from the repository root:

    python tools/gen_rules_doc.py
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from qnxbd.rules import RULES  # noqa: E402

EXAMPLES = {
    "QBD101": (
        "# common.mk — installation and link rules never appear\n"
        "NAME=sensor_bus\n",
        "NAME=sensor_bus\n\ninclude $(MKFILES_ROOT)/qtargets.mk\n",
    ),
    "QBD102": (
        "INSTALLDIR=usr/bin\nNAME=app\n\ninclude $(MKFILES_ROOT)/qtargets.mk\n",
        "ifndef QCONFIG\nQCONFIG=qconfig.mk\nendif\ninclude $(QCONFIG)\n\n"
        "INSTALLDIR=usr/bin\nNAME=app\n\ninclude $(MKFILES_ROOT)/qtargets.mk\n",
    ),
    "QBD103": (
        "# nto/aarch64le/o/Makefile — no subdirectories here\ninclude recurse.mk\n",
        "# nto/aarch64le/o/Makefile\ninclude ../../../common.mk\n",
    ),
    "QBD104": (
        "sensor_bus/\n  common.mk          # nothing below it\n",
        "sensor_bus/\n  common.mk\n  Makefile           # LIST=OS\n  nto/aarch64le/o/Makefile\n",
    ),
    "QBD105": (
        "# Makefile\ninclude recurse.mk\n",
        "# Makefile\nLIST=OS\n\ninclude recurse.mk\n",
    ),
    "QBD106": (
        "# nto/aarch64le/o/Makefile\ninclude ../../common.mk    # common.mk lives one level higher\n",
        "# nto/aarch64le/o/Makefile\ninclude ../../../common.mk\n",
    ),
    "QBD108": (
        "include $(QCONFIG)\ninclude config.mk        # file does not exist\n",
        "include $(QCONFIG)\ninclude $(PROJECT_ROOT)/config.mk\n",
    ),
    "QBD109": (
        "sensor_bus/Makefile            LIST=OS\n"
        "sensor_bus/nto/                (no Makefile)\n"
        "sensor_bus/nto/aarch64le/o/Makefile\n",
        "sensor_bus/Makefile            LIST=OS\n"
        "sensor_bus/nto/Makefile        LIST=CPU\n"
        "sensor_bus/nto/aarch64le/Makefile  LIST=VARIANT\n"
        "sensor_bus/nto/aarch64le/o/Makefile\n",
    ),
    "QBD201": ("LIBS += -lscreen -lcairo\n", "LIBS += screen cairo\n"),
    "QBD202": ("NAME=\n", "NAME=sensor_bus\n"),
    "QBD203": ("INSTALLDIR=/usr/bin\n", "INSTALLDIR=usr/bin\n"),
    "QBD205": (
        "# app.use missing; qtargets.mk looks for $(PROJECT_ROOT)/$(NAME).use\n",
        "cd app && ./app --help 2> app.use   # or: USEFILE=\n",
    ),
    "QBD207": (
        "CCFLAGS += -Wall -O2      # reaches qcc, not q++\n",
        "CCFLAGS += -Wall -O2\nCXXFLAGS += -Wall -O2\n",
    ),
    "QBD208": ("EXTRA_SRCVPATH=$(PRODUCT_ROOT)/source   # directory is gone\n",
               "EXTRA_SRCVPATH=$(PRODUCT_ROOT)/src\n"),
    "QBD209": ("SRCS=main.c missing.c\n", "SRCS=main.c sensor.c\n"),
    "QBD301": (
        "NAME=sensor_bus\nINSTALLDIR=usr/lib\n",
        "NAME=sensor_bus\nINSTALLDIR=usr/lib\nSO_VERSION=1\n",
    ),
    "QBD302": ("nto/aarch64le/o@2/      # '@' is not a variant character\n",
               "nto/aarch64le/o.2/\n"),
    "QBD303": ("sensor_bus/aarch64le/o/    # two components: CPU, VARIANT\n",
               "sensor_bus/nto/aarch64le/o/\n"),
    "QBD304": (
        "sensor_bus/nto/x86_64/o/\n"
        "sensor_bus/x86_64/o/        # same OS/CPU/VARIANT\n",
        "sensor_bus/nto/x86_64/o/\n",
    ),
    "QBD305": (
        "agent_a/  NAME=agent   INSTALLDIR=usr/bin\nagent_b/  NAME=agent   INSTALLDIR=usr/bin\n",
        "agent_a/  NAME=agent_a INSTALLDIR=usr/bin\nagent_b/  NAME=agent_b INSTALLDIR=usr/bin\n",
    ),
    "QBD306": (
        "INSTALLDIR=usr/lib        # for an executable\n",
        "INSTALLDIR=usr/bin\n",
    ),
    "QBD307": (
        "nto/x86_64/o.le/          # x86 has no bi-endian mode\n",
        "nto/x86_64/o/\n",
    ),
    "QBD401": (
        "alpha links beta; beta links alpha\n",
        "move the shared code into a third project both link\n",
    ),
    "QBD402": (
        "product/Makefile: include recurse.mk\n"
        "  agent_telemetry/   (links sensor_bus)\n"
        "  sensor_bus/        (builds it)\n",
        "# product/Makefile\nEARLY_DIRS=sensor_bus\n\ninclude recurse.mk\n",
    ),
    "QBD403": (
        "agent_telemetry/nto/aarch64le/ links sensor_bus, built only for x86_64\n",
        "add an aarch64le variant of sensor_bus\n",
    ),
    "QBD404": (
        "two projects both set NAME=util\n",
        "one producer per stem, or rename one library\n",
    ),
    "QBD405": (
        "LIBPREF_m=-Bstatic\nLIBS+=screen\n",
        "LIBPREF_m=-Bstatic\nLIBS+=screen m\n",
    ),
}

HEADER = """# Rule catalogue

Every rule below is a convention that the QNX SDP 8.0 common makefiles rely on.
Each one names the documentation page it encodes, states what a violation costs
you in practice, and shows the shape of the fix.

`qnxbd rules` prints this list; `qnxbd explain <ID>` prints one entry.

| ID | Severity | Rule | Tags | Fixable |
|----|----------|------|------|---------|
"""


def code(text: str) -> str:
    return f"```make\n{text.rstrip()}\n```"


def main() -> int:
    out = [HEADER]
    for rule in RULES:
        out.append(f"| `{rule.id}` | {rule.severity} | {rule.title} | "
                   f"{', '.join(rule.tags)} | {'yes' if rule.fixable else ''} |")
    out.append("")
    for rule in RULES:
        out.append(f"## {rule.id} — {rule.title}")
        out.append("")
        out.append(f"**Severity:** {rule.severity} · **Tags:** "
                   f"{', '.join(rule.tags)}"
                   f"{' · **fixable**' if rule.fixable else ''}")
        out.append("")
        out.append(rule.summary)
        out.append("")
        example = EXAMPLES.get(rule.id)
        if example:
            bad, good = example
            out.append("Not this:")
            out.append("")
            out.append(code(bad))
            out.append("This:")
            out.append("")
            out.append(code(good))
        out.append(f"[QNX SDP 8.0 documentation]({rule.doc})")
        out.append("")
    text = "\n".join(out)
    target = ROOT / "docs" / "rules.md"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")
    print(f"wrote {target} ({len(RULES)} rules, {len(text.splitlines())} lines)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
