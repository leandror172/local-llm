"""Tracking-file I/O — the ONE read path and the ONE write path (session-arcs step 0.5; ARC-D10, ARC-D17).

**Writes are temp-and-rename** (ARC-D10): ``<target>.st-tmp`` is written beside the target, flushed to
disk, read back and compared, then ``os.replace``d over the target — so any reader, a sync client such as
OneDrive included, sees the complete old file or the complete new one, never half. A failure at any
point leaves the target untouched and removes the temp file.

**A NEW file is created exclusively** (``create_text``, step 1.6): a session entry must never replace
one that is already there, and ``os.replace`` would. So it is opened with ``O_EXCL`` — which leaves no
moment where another writer's file could be overwritten — written, flushed and read back; a failure
after the create removes the file again.

**UTF-8 always, never the platform default.** On native Windows the default is the ANSI code page:
reading UTF-8 tracking files that way garbles them or crashes (simulated here with an ASCII default —
``st-resume`` died with ``UnicodeDecodeError``), and writing in it re-encodes them. Reads and writes
change TOGETHER: fixing only the writes would double-encode every non-ASCII character on Windows.

**Line endings behave as on Linux today, everywhere.** A read normalizes CRLF and CR to LF (universal
newlines, as ``Path.read_text`` does); a write puts the string's bytes on disk unchanged — text is
encoded to bytes first, so no text-mode newline translation can happen (on Windows ``write_text`` would
turn every LF into CRLF, rewriting each tracking file's every line).
"""

from __future__ import annotations

import os
import shutil
from pathlib import Path

TMP_SUFFIX = ".st-tmp"
ENCODING = "utf-8"


class AtomicWriteError(OSError):
    """The temp file did not read back as the bytes written; the target was left untouched."""


def read_text(path: Path) -> str:
    """The file's text, decoded as UTF-8 with universal newlines (CRLF and CR become LF)."""
    return path.read_text(encoding=ENCODING)


def write_bytes(path: Path, data: bytes) -> None:
    """Replace ``path``'s content with ``data`` atomically. The parent directory must already exist.

    1. Write ``data`` to ``path.with_name(path.name + TMP_SUFFIX)`` in binary mode — replacing a stale
       temp file a crash left behind — then flush and ``os.fsync`` it.
    2. If ``path`` exists, copy its permission bits onto the temp file (``shutil.copymode``): the rename
       would otherwise give the target the temp file's default mode.
    3. Confirm: ``_read_back(temp)`` must equal ``data``, else raise ``AtomicWriteError``.
    4. ``os.replace(temp, path)``.

    On ANY exception once the temp file may exist, remove it (a missing temp file is not an error) and
    re-raise the original exception; ``path`` is untouched.
    """
    temp = path.with_name(path.name + TMP_SUFFIX)
    try:
        with open(temp, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        if path.exists():
            shutil.copymode(path, temp)
        if _read_back(temp) != data:
            raise AtomicWriteError(f"Temp file content does not match written data: {path}")
        os.replace(temp, path)
    except BaseException:
        temp.unlink(missing_ok=True)
        raise


def write_text(path: Path, text: str) -> None:
    """``write_bytes(path, text.encode(ENCODING))`` — encoded first, so no newline translation."""
    write_bytes(path, text.encode(ENCODING))


def create_text(path: Path, text: str) -> None:
    """Create ``path`` holding ``text`` (UTF-8, no newline translation), or raise ``FileExistsError``
    when anything is already there — never overwriting it. The parent directory must already exist.
    On any failure after the file was created, it is removed again and the exception re-raised."""
    data = text.encode(ENCODING)
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0), 0o644)
    try:
        with os.fdopen(descriptor, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        if _read_back(path) != data:
            raise AtomicWriteError(f"New file content does not match written data: {path}")
    except BaseException:
        path.unlink(missing_ok=True)
        raise


def _read_back(path: Path) -> bytes:
    """The bytes of ``path`` as stored — the confirm step's read, kept separate so a test can simulate a
    short or corrupted write."""
    return path.read_bytes()
