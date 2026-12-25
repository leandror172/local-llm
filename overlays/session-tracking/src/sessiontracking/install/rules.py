"""The rules block in a harness's rules file (step 4.1; contract 3.6, ARC-D15).

The block is the package's rules text between today's markers — the opening one names the overlay and the version,
``VERSION``; the closing one has no version — so a migrated repository's v11 block is REPLACED where it stands. With
no block, the block is added at the end of the file after one blank line; with no file, the file is made. Everything
outside the block keeps its bytes, the line ends of a CRLF file included: the block is written in the file's line
ends. A file that is not UTF-8, that holds an opening marker without its closing one (or a closing one alone), or
two blocks is refused (``RulesRefusal``), naming the file — nothing here guesses where a broken block ends.

**ONE reading of Markdown's code, for the imports and for the markers alike** (review 4.1-2 C, F9; R8):
``code_ranges`` — fenced blocks (a fence of three or more backticks or tildes, closed by a run of the same character
at least as long, or by the end of the file) and, outside them, code spans (a run of N backticks closed by the next
run of exactly N). A marker that lies inside code is refused in a sentence of its own: the install cannot tell an
example from the block it replaces. A block is not added at the end of a file that ends inside a fence: it would
be read as code.

**Imports** (contract 3.5, ARC-D15): Claude Code's ``@path`` outside code — a relative path is read from the
importing file's folder, ``@~/…`` from the home folder, ``\\ `` is a space in the path. ``imports_of`` answers one
file's DIRECT imports; how deep a harness follows them is ``reads.files_read``'s.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import List, Optional, Sequence, Tuple

#: The rules block's version: the markers this package writes. One constant.
VERSION = 12
OVERLAY = "session-tracking"
OPENING = re.compile(r"<!-- overlay:" + re.escape(OVERLAY) + r" v(\d+) -->")
CLOSING = f"<!-- /overlay:{OVERLAY} -->"


class RulesRefusal(Exception):
    """A rules file the install will not edit; the message names it."""


def opening_marker(version: int = VERSION) -> str:
    return f"<!-- overlay:{OVERLAY} v{version} -->"


def the_block(rules: str, newline: str = "\n") -> str:
    """The block for the rules text ``rules``: the opening marker, the text without its trailing white space, the
    closing marker — its lines joined by ``newline``, no newline after the closing marker."""
    lines = [opening_marker(), *rules.rstrip().split("\n"), CLOSING]
    return newline.join(line.rstrip("\r") for line in lines)


def newline_of(text: str) -> str:
    """The line end a file's text is written in: CRLF when it holds one, else LF."""
    return "\r\n" if "\r\n" in text else "\n"


def block_version(text: str, path: Path) -> Optional[int]:
    """The version of the one block ``text`` holds, ``None`` when it holds none — refused as ``block_span`` refuses."""
    span = block_span(text, path)
    return None if span is None else int(OPENING.match(text, span[0]).group(1))


def block_span(text: str, path: Path) -> Optional[Tuple[int, int]]:
    """``(start, end)`` of the one block in ``text`` — from its opening marker to past its closing one — or ``None``
    when ``text`` holds neither marker. A marker inside code, and a broken block, are refused, each case in its own
    sentence."""
    _refuse_a_marker_in_code(text, path)
    openings = list(OPENING.finditer(text))
    if len(openings) > 1 or text.count(CLOSING) > 1:
        raise RulesRefusal(f"{path} holds two session-tracking rules blocks; the install replaces one block and "
                           f"cannot tell which is meant. Keep one, mend it by hand and run again.")
    end = text.find(CLOSING, openings[0].end()) if openings else -1
    if openings and end == -1:
        raise RulesRefusal(f"{path} holds the opening marker of the session-tracking rules block and no closing "
                           f"marker after it; where the block ends cannot be told. Mend it by hand and run again.")
    if not openings and CLOSING in text:
        raise RulesRefusal(f"{path} holds the closing marker of the session-tracking rules block and no opening "
                           f"marker before it; where the block starts cannot be told. Mend it by hand and run again.")
    return (openings[0].start(), end + len(CLOSING)) if openings else None


def with_block(text: str, block_lf: str, path: Path) -> str:
    """The rules file ``text`` with ``block_lf`` (the block, LF line ends) in it, in the file's own line ends: the
    old block replaced where it stands, else the block added at the end after one blank line."""
    newline = newline_of(text)
    block = block_lf.replace("\n", newline)
    span = block_span(text, path)
    if span is not None:
        return text[:span[0]] + block + text[span[1]:]
    _refuse_an_open_fence_at_the_end(text, path)
    return text + _before_an_added_block(text, newline) + block + newline


def _refuse_a_marker_in_code(text: str, path: Path) -> None:
    """A marker inside a fenced block or a code span is an example, not a block: which is meant cannot be told."""
    code = code_ranges(text)
    found = next((match for match in _markers(text) if _inside(match.start(), code)), None)
    if found is not None:
        line = text.count("\n", 0, found.start()) + 1
        raise RulesRefusal(f"{path} holds a session-tracking marker inside code (line {line}): the install cannot "
                           f"tell an example from the block it replaces. Take the marker out of the code, or out of "
                           f"the file, and run again.")


def _markers(text: str) -> List["re.Match"]:
    return [*OPENING.finditer(text), *re.finditer(re.escape(CLOSING), text)]


def _refuse_an_open_fence_at_the_end(text: str, path: Path) -> None:
    """A block added after a fence that is never closed would be read as code."""
    if any(end == len(text) and not _closes_on_its_last_line(text, start) for start, end in _fenced_blocks(text)):
        raise RulesRefusal(f"{path} ends inside a fenced code block that is never closed: a block added at its end "
                           f"would be read as code. Close the fence and run again.")


def _closes_on_its_last_line(text: str, start: int) -> bool:
    """Whether the fenced block opening at ``start`` is closed by the last line of ``text``."""
    lines = text[start:].splitlines()
    return len(lines) > 1 and _closes(lines[-1], _opening_fence(lines[0]))


def _before_an_added_block(text: str, newline: str) -> str:
    """What goes between a file's text and a block added after it: enough line ends for ONE blank line."""
    if not text:
        return ""
    if text.endswith(newline + newline):
        return ""
    return newline if text.endswith(newline) else newline + newline


#: An import: ``@`` at a line's start or after white space, then a path with no white space and no backtick — but
#: for a space escaped ``\ ``.
IMPORT = re.compile(r"(?<!\S)@((?:\\ |[^`\s])+)")
#: A fence: at most three spaces, then three or more backticks or tildes, then its info string.
FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")
BACKTICKS = re.compile(r"`+")


def imports_of(text: str, folder: Path, home: Path) -> Tuple[Path, ...]:
    """The files a Claude Code rules file imports DIRECTLY, in order, each once: every ``@path`` outside code
    (``code_ranges``) — ``~/…`` read from ``home``, a relative path from ``folder``. Reads nothing."""
    code = code_ranges(text)
    found = [_imported_path(match.group(1).replace("\\ ", " "), folder, home)
             for match in IMPORT.finditer(text) if not _inside(match.start(), code)]
    return tuple(dict.fromkeys(found))


def _imported_path(raw: str, folder: Path, home: Path) -> Path:
    """The file ``@raw`` names: ``~/`` from ``home``, an absolute path as it is, anything else from ``folder``."""
    if raw.startswith("~/"):
        return home / raw[2:]
    return Path(raw) if Path(raw).is_absolute() else folder / raw


def code_ranges(text: str) -> Tuple[Tuple[int, int], ...]:
    """THE reading of Markdown's code (module doc): the ``(start, end)`` character ranges of ``text`` that are code —
    its fenced blocks, and the code spans of every line outside them — in order."""
    fenced = _fenced_blocks(text)
    spans = [span for start, line in _lines_with_offsets(text) if not _inside(start, fenced)
             for span in _code_spans(line, start)]
    return tuple(sorted((*fenced, *spans)))


def _inside(position: int, ranges: Sequence[Tuple[int, int]]) -> bool:
    return any(start <= position < end for start, end in ranges)


def _lines_with_offsets(text: str) -> List[Tuple[int, str]]:
    """Each line of ``text`` (its line end kept) with the offset it starts at."""
    lines, offset = [], 0
    for line in text.splitlines(keepends=True):
        lines.append((offset, line))
        offset += len(line)
    return lines


def _fenced_blocks(text: str) -> Tuple[Tuple[int, int], ...]:
    """The fenced blocks of ``text``: from the start of the opening fence's line to the end of the closing one's —
    a run of the same character at least as long — or to the end of ``text`` when none closes it."""
    blocks, opened = [], None
    for offset, line in _lines_with_offsets(text):
        if opened is None and _opening_fence(line) is not None:
            opened = (offset, _opening_fence(line))
        elif opened is not None and _closes(line, opened[1]):
            blocks.append((opened[0], offset + len(line)))
            opened = None
    return tuple(blocks) + (((opened[0], len(text)),) if opened is not None else ())


def _opening_fence(line: str) -> Optional[str]:
    """The run of backticks or tildes ``line`` opens a fenced block with, or ``None``: a backtick fence whose info
    string holds a backtick is no fence."""
    match = FENCE.match(line.rstrip("\r\n"))
    if match is None or (match.group(1)[0] == "`" and "`" in match.group(2)):
        return None
    return match.group(1)


def _closes(line: str, opening: str) -> bool:
    """Whether ``line`` closes a block ``opening`` opened: a run of its character at least as long, then white space
    alone."""
    match = FENCE.match(line.rstrip("\r\n"))
    return (match is not None and match.group(1)[0] == opening[0] and len(match.group(1)) >= len(opening)
            and not match.group(2).strip())


def _code_spans(line: str, start: int) -> List[Tuple[int, int]]:
    """The code spans of one line, shifted by ``start``: a run of N backticks closed by the next run of exactly N; a
    run that nothing closes is text, and the reading goes on after it."""
    runs, spans, at = list(BACKTICKS.finditer(line)), [], 0
    while at < len(runs):
        closing = _closing_run(runs, at)
        if closing is None:
            at += 1
            continue
        spans.append((start + runs[at].start(), start + runs[closing].end()))
        at = closing + 1
    return spans


def _closing_run(runs: Sequence["re.Match"], opened: int) -> Optional[int]:
    """The index of the next run as long as ``runs[opened]``, or ``None``."""
    length = len(runs[opened].group())
    return next((index for index in range(opened + 1, len(runs)) if len(runs[index].group()) == length), None)


def text_of(data: bytes, path: Path) -> str:
    """``data`` read as UTF-8, its line ends kept, or the refusal naming ``path``."""
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise RulesRefusal(f"{path} is not UTF-8 text ({exc.reason} at byte {exc.start}); the install edits no "
                           f"rules file it cannot read back byte for byte. Convert it to UTF-8 and run again.")
