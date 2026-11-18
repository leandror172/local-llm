"""Session-log rotation — the in-process port of ``rotate-session-log.sh`` (session-arcs step 0.2).

Archives each spilled entry of ``session-log.md`` into its own file and keeps the ``keep`` newest
entries in the log. ``st-handoff`` calls this in-process (``mechanics.rotate``); the bash script is
retired at step 0.7.

The behaviour is pinned byte-for-byte by ``tests/test_rotate_golden.py``, which runs the SAME
goldens against the bash and this port. One golden differs ON PURPOSE (AB-D8): an unterminated final
line is archived here, where the bash loses it.

Everything works on BYTES, never decoded text, because three bash behaviours depend on it:
- lines end only at ``b"\\n"`` — a ``b"\\r"`` (CRLF, or a lone CR) stays inside the line, exactly as
  ``grep``/``sed`` see it (``bytes.splitlines`` would also split at a lone CR, so it is not used);
- the slug lowercases ASCII only, as ``tr '[:upper:]' '[:lower:]'`` does (``bytes.lower``);
- the date and session number match ASCII digits only (``[0-9]``, not a Unicode-aware ``\\d``).
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import List, Sequence, TextIO

SLUG_MAX = 40


def split_lines(data: bytes) -> List[bytes]:
    """Split ``data`` into lines that each KEEP their ``b"\\n"`` terminator.

    Only ``b"\\n"`` ends a line. A final line with no terminator is returned as-is (without one).
    ``b"".join(split_lines(data)) == data`` always holds. Empty input gives ``[]``.
    """
    raise NotImplementedError


def entry_starts(lines: List[bytes]) -> List[int]:
    """Indexes of the lines that begin an entry: every line starting with ``b"## 20"``.

    Mirrors ``grep -n "^## 20"`` — purely line-based, so a matching line inside a code fence counts
    too (a pinned, kept defect).
    """
    raise NotImplementedError


def archive_name(heading: bytes) -> str:
    """The archive filename for an entry whose heading line is ``heading`` (no ``b"\\n"``).

    ``session-log-<date>-s<N>-<slug>.md``, or ``session-log-<date>-s<N>.md`` when the slug is empty.

    - ``<date>``: the FIRST match of ``[0-9]{4}-[0-9]{2}-[0-9]{2}`` in the heading, else
      ``unknown-date``.
    - ``<N>``: the digits of the FIRST match of ``Session ([0-9]+)``, else ``0``.
    - title: remove the LONGEST prefix matching ``^.*Session [0-9]*: `` (greedy, so the text after
      the LAST marker survives — a pinned, kept defect); when nothing matched, the title is empty.
    - ``<slug>``, applied to the title in this order: ASCII-lowercase; every byte outside
      ``[a-z0-9]`` becomes ``-``; runs of ``-`` collapse to one; ONE leading and ONE trailing ``-``
      removed; THEN cut to the first ``SLUG_MAX`` characters (so a ``-`` at position 40 survives).
    """
    raise NotImplementedError


def rotate_log(
    session_log: Path,
    archive_dir: Path,
    *,
    keep: int = 1,
    dry_run: bool = False,
    out: TextIO = sys.stdout,
) -> None:
    """Rotate ``session_log``, archiving spilled entries into ``archive_dir``.

    In order:
    1. Create ``archive_dir`` (parents, exist-ok) — FIRST, even on a dry run or a no-op (pinned).
    2. Read ``session_log`` as bytes (a missing file reads as ``b""``); find the entries.
    3. If ``count <= keep``: print
       ``session-log.md has {count} session entries (threshold: {keep}) — no rotation needed.``
       and return.
    4. For each spilled entry, oldest-LAST order (entry indexes ``keep`` .. ``count-1``):
       its heading is the entry's first line without its ``b"\\n"`` (a ``b"\\r"`` stays, and is
       printed); its bytes run from that line up to the next entry's first line, or to the END of
       the data for the last entry — an unterminated final line included (AB-D8).
       - dry run: print ``[dry-run] Would archive: {heading} → {name}``;
       - otherwise print ``Archiving: {heading} → {name}`` and write the bytes to
         ``archive_dir / name``, replacing any existing file.
    5. Dry run: print ``[dry-run] No changes made.`` and return, leaving ``session_log`` untouched.
    6. Rewrite ``session_log`` as every line BEFORE entry ``keep``'s first line, then print
       ``Done. Archived {count - keep} entries. session-log.md now has {keep} entries.``

    Printed headings are the heading bytes decoded as UTF-8. Every message is one line ending in
    ``\\n``, written to ``out``.
    """
    raise NotImplementedError


def main(
    argv: Sequence[str],
    repo_root: Path,
    *,
    out: TextIO = sys.stdout,
    err: TextIO = sys.stderr,
) -> int:
    """The script's command line: ``[--keep N] [--dry-run]``, in any order. Returns the exit code.

    - ``--keep N`` sets ``keep`` (default 1); a missing or non-integer ``N`` prints
      ``--keep needs an integer`` to ``err`` and returns 1.
    - ``--dry-run`` sets ``dry_run``.
    - Any other argument prints ``Unknown argument: {arg}`` to ``out`` and returns 1 BEFORE anything
      is created or read.
    Otherwise calls ``rotate_log(repo_root / ".claude" / "session-log.md",
    repo_root / ".claude" / "archive", keep=..., dry_run=..., out=out)`` and returns 0.
    """
    raise NotImplementedError
