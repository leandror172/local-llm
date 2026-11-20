"""Console output encoding for the ``st-*`` commands (ARC-D17: a workflow that runs on native Windows).

On native Windows, Python writes a PIPED stdout in the ANSI code page (cp1252 on a typical install)
rather than UTF-8 — and an agent always pipes a command's output. That code page has no ``═`` (the
resume banner) and no ``→`` (common in commit subjects), so printing either raised
``UnicodeEncodeError`` and the command died. Every command that prints text therefore writes UTF-8,
whatever the platform default.

Measured here by simulation (``PYTHONIOENCODING=cp1252``, output piped): ``st-resume`` crashed on its
first banner line. ``st-handoff`` was not affected — it prints only ``json.dumps`` output, which
escapes non-ASCII. Native Windows itself is checked in build Phase 5, including how each consumer
DECODES the bytes (a PowerShell pipeline may re-decode them in the console code page: garbled, not a
crash).
"""

from __future__ import annotations

import sys


def use_utf8_output() -> None:
    """Make ``sys.stdout`` and ``sys.stderr`` write UTF-8. A stream already writing UTF-8, or one that
    cannot be reconfigured (a test's ``StringIO``), is left alone."""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        encoding = (getattr(stream, "encoding", None) or "").lower().replace("-", "").replace("_", "")
        if reconfigure is not None and encoding != "utf8":
            reconfigure(encoding="utf-8")
