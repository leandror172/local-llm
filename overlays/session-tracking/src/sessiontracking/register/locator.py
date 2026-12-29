# locator.py

import hashlib
import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

#: The prefixes of the block markers session-tracking finds and guards: ``<!-- ref:KEY -->`` and
#: ``<!-- arc:KEY -->`` (session-arcs step 1.3; ARC-D7). A ``ref:`` block is in the repository's ref
#: namespace — ``ref-lookup.sh``, ``check-ref-integrity.py`` and LTG match that literal prefix — so
#: its key must be unique repo-wide. An ``arc:`` block is invisible to all three: every arc's files
#: carry the same keys, by design. THE ONE DEFINITION: the handoff verifier builds its marker
#: invariant from ``MARKER_PREFIXES``, so a prefix the locator can find is a prefix it counts.
REF_PREFIX = "ref"
ARC_PREFIX = "arc"
MARKER_PREFIXES = (REF_PREFIX, ARC_PREFIX)

@dataclass(frozen=True)
class Region:
    kind: str
    mode: str
    start: int
    end: int
    interior: str = ""
    # Optional metadata for diagnostic messages — populated by orchestrator._collect_edits
    role: str = ""
    target: str = ""   # ref-key, task-id, or field label
    file: str = ""     # repo-relative file path

class LocatorError(Exception):
    def __init__(self, message, *, kind="payload"):
        super().__init__(message)
        self.kind = kind

def locate(role: Dict[str, Any], text: str, *, task_id: Optional[str] = None) -> Region:
    locator_type = role["locator"]["type"]
    mode = role["write_mode"]

    if locator_type == "ref_block":
        return _locate_ref_block(role, text, prefix=marker_prefix(role))
    elif locator_type == "field":
        return _locate_field(role, text)
    elif locator_type == "structural":
        return _locate_structural(role, text)
    elif locator_type == "checklist":
        return _locate_checklist(role, text, task_id=task_id)
    else:
        raise ValueError(f"Unknown locator type: {locator_type}")

#: Hex digits of a region's base. 64 bits: this detects a region that CHANGED between a fetch and a
#: handoff, not a forgery, and the base is copied by hand (by a model) into the handoff payload.
BASE_HEX_DIGITS = 16


def region_base(region: Region) -> str:
    """The hash a fetch hands out and the stale-base check compares (ARC-D12): SHA-256 of the
    region's interior as UTF-8, cut to ``BASE_HEX_DIGITS``. It covers the interior and nothing else —
    an edit elsewhere in the file leaves it alone. The interior must come from text read through
    ``fileio`` (LF line ends), or two readers of one file would disagree."""
    return hashlib.sha256(region.interior.encode("utf-8")).hexdigest()[:BASE_HEX_DIGITS]


def marker_prefix(role: Dict[str, Any]) -> str:
    """The prefix of the markers around ``role``'s ``ref_block`` (AB-D16): it follows the role's
    scope, so the register has no field for it and cannot spell an arc file with ``ref:`` blocks.
    A schema-1 role has no scope and keeps ``ref``."""
    return ARC_PREFIX if role.get("scope") == "arc" else REF_PREFIX


def _locate_ref_block(role: Dict[str, Any], text: str, *, prefix: str) -> Region:
    key = role["locator"]["key"]
    open_marker = f"<!-- {prefix}:{key} -->"
    close_marker = f"<!-- /{prefix}:{key} -->"

    start_index = text.find(open_marker)
    end_index = text.find(close_marker)

    if start_index == -1 or end_index == -1:
        file_path = role.get('file', '<file>')
        raise LocatorError(
            f"{prefix} block {open_marker} not found in {file_path} "
            f"(open found={start_index != -1}, close found={end_index != -1}). "
            f"Check the marker exists and is spelled exactly.",
            kind="payload")

    if text.count(open_marker) > 1 or text.count(close_marker) > 1:
        file_path = role.get('file', '<file>')
        raise LocatorError(
            f"{prefix} block {open_marker} duplicated in {file_path}: "
            f"found {text.count(open_marker)} open markers and {text.count(close_marker)} close markers. "
            f"Each key should appear exactly once.",
            kind="payload")

    interior_start = text.index("\n", start_index) + 1
    interior_end = end_index

    return Region(
        kind="ref_block",
        mode=role["write_mode"],
        start=interior_start,
        end=interior_end,
        interior=text[interior_start:interior_end]
    )

def _locate_field(role: Dict[str, Any], text: str) -> Region:
    label = role["locator"]["label"]
    pattern = re.compile(rf"^\*\*{re.escape(label)}:\*\*\s*(.*)$", re.MULTILINE)

    matches = list(pattern.finditer(text))

    if len(matches) != 1:
        file_path = role.get('file', '<file>')
        raise LocatorError(
            f"field **{label}:** not found or duplicated in {file_path} "
            f"(found {len(matches)} matches, need exactly 1). "
            f"Check the field name is exact.",
            kind="payload")

    match = matches[0]
    start, end = match.span(1)
    return Region(
        kind="field",
        mode=role["write_mode"],
        start=start,
        end=end,
        interior=text[start:end]
    )

def _locate_structural(role: Dict[str, Any], text: str) -> Region:
    pattern = role["locator"]["pattern"]
    occurrence = role["locator"]["occurrence"] - 1
    position = role["locator"]["position"]

    lines = text.splitlines()
    matches = [i for i, line in enumerate(lines) if re.match(pattern, line)]

    if len(matches) < occurrence + 1:
        file_path = role.get('file', '<file>')
        raise LocatorError(
            f"pattern occurrence {occurrence + 1} not found in {file_path} "
            f"(pattern: {pattern!r}, found {len(matches)} total matches, need at least {occurrence + 1}). "
            f"Verify the pattern and occurrence number.",
            kind="payload")

    match_index = matches[occurrence]
    line_start = sum(len(line) + 1 for line in lines[:match_index])
    line_end = line_start + len(lines[match_index])

    if position == "after":
        return Region(
            kind="structural",
            mode=role["write_mode"],
            start=line_end + 1,
            end=line_end + 1
        )
    elif position == "before":
        return Region(
            kind="structural",
            mode=role["write_mode"],
            start=line_start,
            end=line_start
        )
    else:
        raise ValueError(f"Unknown position: {position}")

# ---- the id of a task line: THE ONE definition (session-arcs step 1.7; AB-D21) ----------------------
# A checkoff finds its line by it, and a schema-2 handoff checks the ids it files by it — so what a
# filed task's id IS and what a checkoff will match can never disagree.

#: A task line's id is looked for in its first this-many characters only: ids sit right after
#: ``- [ ]``, and description text that mentions another id is never within that prefix.
TASK_ID_WINDOW = 40
#: The characters that continue an id on either side; anything else bounds it. ``-`` is NOT one, so
#: ``T-119-history`` names ``T-119`` (a live schema-1 hazard measured for AB-D21, left as it is).
_ID_INTERNAL = "A-Za-z0-9."
#: The marks of an open task line, and of any task line — open or done.
OPEN, OPEN_OR_DONE = " ", " xX"


def _task_line_pattern(marks: str) -> "re.Pattern[str]":
    """A task line: ``- [<mark>]`` at the very start of a line, ``<mark>`` one of ``marks``."""
    return re.compile(rf"^- \[[{marks}]\].*$", re.MULTILINE)


def _bounded(pattern: str) -> "re.Pattern[str]":
    """``pattern`` as an id: not continued by an id character on either side."""
    return re.compile(rf"(?<![{_ID_INTERNAL}]){pattern}(?![{_ID_INTERNAL}])")


def key_prefix_pattern(key: str) -> "re.Pattern[str]":
    """Where text already holds an id ``key`` would mint (ARC-D13 (2), session-arcs step 1.8): ``key``
    not continued on its LEFT by an id character, then ``-`` and a digit — ``GPT-5`` and ``(GPT-5.1)``
    for ``GPT``, never ``XGPT-5``. Only the left side is bounded: an arc keyed ``GPT`` would also make
    ``GPT-4o`` read as the start of one of its ids. Search a line with it; anywhere, not in a window."""
    return re.compile(rf"(?<![{_ID_INTERNAL}]){re.escape(key)}-[0-9]")


def names_task(line: str, task_id: str) -> bool:
    """Whether the task line ``line`` names ``task_id`` — the id, bounded, in its window."""
    return _bounded(re.escape(task_id)).search(line[:TASK_ID_WINDOW]) is not None


def task_ids_on(line: str, shape: str) -> List[str]:
    """Every id of the regex ``shape`` that the task line ``line`` names, in order."""
    return [match.group() for match in _bounded(shape).finditer(line[:TASK_ID_WINDOW])]


def task_lines(text: str, *, marks: str = OPEN_OR_DONE) -> List["re.Match[str]"]:
    """The task lines of ``text`` whose mark is one of ``marks`` — every one, by default."""
    return list(_task_line_pattern(marks).finditer(text))


def open_task_lines_naming(text: str, task_id: str) -> List["re.Match[str]"]:
    """The OPEN task lines of ``text`` that name ``task_id`` — what a checkoff could flip."""
    return [match for match in task_lines(text, marks=OPEN) if names_task(match.group(), task_id)]


# ---- the extent of a task: THE ONE definition (session-arcs step 1.8; AB-D22 (3)) --------------------
# What `st-arc close` moves when it moves a task. AB-D22 first stated it as "the task line and every
# following line up to the next top-level checklist line, heading, block marker or the region's end";
# measured on the five real task files (2026-12-07) that rule swallowed a `---` rule, the NEXT
# section's opening prose and a `- [~]` task. A task's body is what is INDENTED under it.

#: A line holding a block marker, under any prefix the locator finds. Its own regex, built from the
#: same tuple: the verifier's lives in the handoff, which this primitive does not import.
_MARKER_IN_LINE = re.compile(r"<!-- /?(?:%s):[^>]+ -->" % "|".join(re.escape(prefix) for prefix in MARKER_PREFIXES))


def open_task_extents(text: str) -> List[Tuple[int, int]]:
    """``(start, end)`` of each OPEN task of ``text``, in order: its task line (``task_lines``'s rule —
    ``- [ ]`` at the very start of a line) and the body under it — every following line that is
    INDENTED, and the blank lines between such lines. It ends before the first non-blank line at
    column 0 (the next task of any mark, a heading, a rule, prose, a marker), before any line holding
    a block marker even indented, or at the end of ``text``; blank lines after the body stay behind.
    ``end`` is past the last line's newline, when it has one."""
    return [(match.start(), _body_end(text, match.end())) for match in task_lines(text, marks=OPEN)]


def _body_end(text: str, after_task_line: int) -> int:
    end = at = _past_line(text, after_task_line)
    while at < len(text):
        line_end = _past_line(text, at)
        line = text[at:line_end]
        if line.strip() and not _is_body_line(line):
            break
        if line.strip():
            end = line_end
        at = line_end
    return end


def _is_body_line(line: str) -> bool:
    """An indented line that holds no block marker — part of the task above it."""
    return line[:1] in (" ", "\t") and not _MARKER_IN_LINE.search(line)


def _past_line(text: str, at: int) -> int:
    """The offset past the newline ending the line ``at`` is on — or the end of ``text``."""
    newline = text.find("\n", at)
    return len(text) if newline == -1 else newline + 1


def _locate_checklist(role: Dict[str, Any], text: str, *, task_id: Optional[str] = None) -> Region:
    if not task_id:
        raise ValueError("task_id is required for checklist locator")

    matches = open_task_lines_naming(text, task_id)

    if len(matches) != 1:
        file_path = role.get('file', '<file>')
        raise LocatorError(
            f"task id {task_id} matched {len(matches)} checklist items in {file_path} (need exactly 1). "
            f"If 0: the task isn't an unchecked '- [ ]' line. If >1: the id is ambiguous.",
            kind="payload")

    start, end = matches[0].span()
    return Region(
        kind="checklist",
        mode=role["write_mode"],
        start=start,
        end=end,
        interior=text[start:end]
    )
