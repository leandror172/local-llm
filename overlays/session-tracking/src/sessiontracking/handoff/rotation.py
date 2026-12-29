"""Session-log rotation — the in-process port of ``rotate-session-log.sh`` (session-arcs step 0.2).

Archives each spilled entry of ``session-log.md`` into its own file and keeps the ``keep`` newest
entries in the log. ``st-handoff`` calls this in-process (``mechanics.rotate``); ``st-rotate``
(``cli``) is the command, and the shipped ``rotate-session-log.sh`` is a thin wrapper over it
(step 0.7).

The behaviour is pinned byte-for-byte by ``tests/test_rotate_golden.py``, which runs the SAME
goldens in-process and through the wrapper; until 0.7 they ran against the bash this replaced. One
golden differs from the bash ON PURPOSE (AB-D8): an unterminated final line is archived here, where
the bash lost it.

Everything works on BYTES, never decoded text, because three bash behaviours depend on it:
- lines end only at ``b"\\n"`` — a ``b"\\r"`` (CRLF, or a lone CR) stays inside the line, exactly as
  ``grep``/``sed`` see it (``bytes.splitlines`` would also split at a lone CR, so it is not used);
- the slug lowercases ASCII only, as ``tr '[:upper:]' '[:lower:]'`` does (``bytes.lower``);
- the date and session number match ASCII digits only (``[0-9]``, not a Unicode-aware ``\\d``).
"""

from __future__ import annotations

import re
import sys
from pathlib import Path
from typing import List, Optional, Sequence, TextIO

from sessiontracking import fileio
from sessiontracking.console import use_utf8_output
from sessiontracking.register import RegistryError, load_register
from sessiontracking.roots import RootError, Roots, check_default_root, check_tracked, resolve_roots, work_tree_top

SLUG_MAX = 40


def split_lines(data: bytes) -> List[bytes]:
    """Split ``data`` into lines that each KEEP their ``b"\\n"`` terminator.

    Only ``b"\\n"`` ends a line. A final line with no terminator is returned as-is (without one).
    ``b"".join(split_lines(data)) == data`` always holds. Empty input gives ``[]``.
    """
    parts = data.split(b"\n")
    lines = [part + b"\n" for part in parts[:-1]]
    if parts[-1]:
        lines.append(parts[-1])
    return lines


def entry_starts(lines: List[bytes]) -> List[int]:
    """Indexes of the lines that begin an entry: every line starting with ``b"## 20"``.

    Mirrors ``grep -n "^## 20"`` — purely line-based, so a matching line inside a code fence counts
    too (a pinned, kept defect).
    """
    return [i for i, line in enumerate(lines) if line.startswith(b"## 20")]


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
    date_match = re.search(rb"[0-9]{4}-[0-9]{2}-[0-9]{2}", heading)
    entry_date = date_match.group(0).decode("ascii") if date_match else "unknown-date"

    number_match = re.search(rb"Session ([0-9]+)", heading)
    entry_n = number_match.group(1).decode("ascii") if number_match else "0"

    title = re.sub(rb"^.*Session [0-9]*: ", b"", heading, count=1)
    if title == heading:
        title = b""

    slug = re.sub(rb"[^a-z0-9]", b"-", title.lower())
    slug = re.sub(rb"-+", b"-", slug).strip(b"-")[:SLUG_MAX]  # strip after collapse = one each

    if slug:
        return f"session-log-{entry_date}-s{entry_n}-{slug.decode('ascii')}.md"
    return f"session-log-{entry_date}-s{entry_n}.md"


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
    archive_dir.mkdir(parents=True, exist_ok=True)

    data = session_log.read_bytes() if session_log.exists() else b""
    lines = split_lines(data)
    entry_indices = entry_starts(lines)

    count = len(entry_indices)
    if count <= keep:
        print(f"session-log.md has {count} session entries (threshold: {keep}) — no rotation needed.", file=out)
        return

    for i in range(keep, count):
        start_line = entry_indices[i]
        end_line = entry_indices[i + 1] if i + 1 < count else len(lines)
        heading = lines[start_line].rstrip(b"\n")
        entry_bytes = b"".join(lines[start_line:end_line])
        name = archive_name(heading)

        if dry_run:
            print(f"[dry-run] Would archive: {heading.decode('utf-8')} → {name}", file=out)
        else:
            print(f"Archiving: {heading.decode('utf-8')} → {name}", file=out)
            fileio.write_bytes(archive_dir / name, entry_bytes)

    if dry_run:
        print("[dry-run] No changes made.", file=out)
        return

    new_log_data = b"".join(lines[:entry_indices[keep]])
    fileio.write_bytes(session_log, new_log_data)

    print(f"Done. Archived {count - keep} entries. session-log.md now has {keep} entries.", file=out)


def main(
    argv: Sequence[str],
    roots: Roots,
    *,
    out: TextIO = sys.stdout,
    err: TextIO = sys.stderr,
) -> int:
    """The script's command line: ``[--keep N] [--dry-run]``, in any order. Returns the exit code.

    - ``--keep N`` sets ``keep`` (default 1); a missing, non-integer or negative ``N`` prints
      ``--keep needs an integer`` to ``err`` and returns 1.
    - ``--dry-run`` sets ``dry_run``.
    - Any other argument prints ``Unknown argument: {arg}`` to ``out`` and returns 1 BEFORE anything
      is created or read.
    Otherwise calls ``rotate_log(roots.session_log, roots.archive, keep=..., dry_run=..., out=out)``
    and returns 0. (The tracking root is resolved by the caller — step 0.4.)
    """
    keep = 1
    dry_run = False

    i = 0
    while i < len(argv):
        arg = argv[i]
        if arg == "--keep":
            if i + 1 >= len(argv):
                print("--keep needs an integer", file=err)
                return 1
            try:
                keep = int(argv[i + 1])
                if keep < 0:
                    raise ValueError
            except ValueError:
                print("--keep needs an integer", file=err)
                return 1
            i += 2
        elif arg == "--dry-run":
            dry_run = True
            i += 1
        else:
            print(f"Unknown argument: {arg}", file=out)
            return 1

    rotate_log(
        roots.session_log,
        roots.archive,
        keep=keep,
        dry_run=dry_run,
        out=out,
    )
    return 0


def cli(argv: Optional[Sequence[str]] = None) -> int:
    """``st-rotate [--repo-root PATH] [--keep N] [--dry-run]`` — the command (step 0.7).

    ``--repo-root`` is recognised only as the FIRST argument (the wrapper always passes it there); it names
    the project (its work tree's top is taken, T-190) and defaults to the work tree the command runs in.
    Everything after it goes to ``main`` VERBATIM, so its
    messages — ``Unknown argument: …`` on stdout, ``--keep needs an integer`` on stderr — are exactly
    what the goldens pin. The tracking root is resolved as every ``st-*`` command resolves it; a project
    that is not tracked is refused first, in ``roots.check_tracked``'s sentence (step 4.2; AB-D37 (5)), and a
    non-default root is refused before anything is touched (AB-D10). Rotation is schema 1's: under
    register schema 2 every session is a file of its own and there is no log to rotate, so a
    repository whose register is schema 2 — or cannot be read — is refused (step 1.6). ``argv``
    of ``None`` means ``sys.argv[1:]``.
    """
    use_utf8_output()
    args = list(sys.argv[1:] if argv is None else argv)
    project = Path.cwd()
    if args[:1] == ["--repo-root"]:
        if len(args) < 2:
            print("--repo-root needs a path", file=sys.stderr)
            return 1
        project, args = Path(args[1]), args[2:]
    try:
        roots = _roots_to_rotate(project)
    except (RootError, RegistryError) as exc:
        print(f"st-rotate: {exc}", file=sys.stderr)
        return 2
    return main(args, roots, out=sys.stdout, err=sys.stderr)


def _roots_to_rotate(project: Path) -> Roots:
    """The roots of the project whose session log ``st-rotate`` rotates — refused (``RootError`` /
    ``RegistryError``) when it is not tracked, when its register is schema 2, and at any root but the default."""
    roots = resolve_roots(work_tree_top(project))
    check_tracked(roots.project, lambda: roots.source)
    if roots.registry.exists() and load_register(roots.registry, schemas=(1, 2)).version == 2:
        raise RootError(
            "this repository's register is schema 2: every session is written as a file of "
            "its own, so there is no session log to rotate — and rotating a log left from "
            "before the migration would archive entries nothing writes any more")
    check_default_root(roots, "st-rotate")
    return roots


if __name__ == "__main__":
    sys.exit(cli())
