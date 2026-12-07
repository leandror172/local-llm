"""``st-arc close``'s move, in memory (session-arcs step 1.8, slice C; ARC-D6 items 2, 5, 6, ARC-D8,
AB-D22 (3)).

Texts in, texts out — ``lifecycle.close`` reads the files, refuses, writes and commits.

- **The move.** ``without_open_tasks`` cuts every OPEN task of the arc's task file out, each with its
  extent (``locator.open_task_extents``: the task line and the indented body under it); done tasks and
  ``- [~]`` lines stay. ``appended_to_region`` puts them, in order, at the END of the shared
  task-append role's region — on lines of their own, each ending in a newline. Ids are kept: the
  lines are moved byte for byte.
- **The destination is found by property**, never by a role name (AB-D21 (3)):
  ``task_append_destinations`` — the SHARED roles for which ``is_task_append`` holds. In the register
  as loaded an arc's task-append role passes ``is_task_append`` too; scope tells them apart.
- **Conservation is the proof** (``prove_conserved``), because ``verify`` does not cover removing
  lines. It reads only the four texts and the destination's locator — never the extents the mover
  used — and refuses, as a tool bug, unless: (a) the shared file changed only inside its append
  region, by lines appended after the ones it held; (b) the arc's task file only lost whole lines;
  (c) the lines the region gained are the lines the arc file lost (a multiset of whole lines — so
  every task line and every id is conserved, only its file changes); (d) no block marker of either
  file moved; (e) no open task line stays in the arc's file; (f) no done task line left it.
- **What close prints** (``arc_regions``): every ARC-scoped ``ref_block`` role of the arc, in register
  order — the reading guide and the watch list are among them, found by scope — with its interior
  and its base (``locator.region_base``, what ``st-resume --region … --arc`` prints). A region that
  cannot be found is listed with why, never refused: closing does not depend on it.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass
from typing import Callable, List, Mapping, Optional, Sequence, Tuple

from sessiontracking.handoff.tasks import TASK_ID_SHAPE
from sessiontracking.handoff.verifier import block_markers
from sessiontracking.register import LocatorError, Register, TaskFile, is_task_append, locate, region_base, task_files
from sessiontracking.register.locator import OPEN, open_task_extents, task_ids_on, task_lines

#: The locator type whose regions close prints.
REF_BLOCK = "ref_block"
DONE = "xX"
_LINE = re.compile(r"[^\n]*\n|[^\n]+\Z")


class NotConserved(Exception):
    """The move computed would not conserve the task files — a defect in this package."""


@dataclass(frozen=True)
class ShownRegion:
    """One arc region as close prints it: its interior and base, or why it could not be read."""

    role: str
    file: str
    interior: Optional[str] = None
    base: Optional[str] = None
    error: Optional[str] = None


# ---- the move -------------------------------------------------------------------------------------

def without_open_tasks(arc_text: str) -> Tuple[str, List[str]]:
    """``(the arc's task file without its open tasks, each open task's text in order)``."""
    extents = open_task_extents(arc_text)
    kept = [arc_text[end:start] for (_, end), (start, _) in zip([(0, 0)] + extents, extents + [(len(arc_text), 0)])]
    return "".join(kept), [arc_text[start:end] for start, end in extents]


def appended_to_region(shared_text: str, spec: Mapping, chunks: Sequence[str]) -> str:
    """``shared_text`` with ``chunks`` appended at the end of ``spec``'s region, each on lines of its
    own: a newline is added after a chunk that lacks one, and before them when the region's last line
    lacks one."""
    region = locate(dict(spec), shared_text)
    lead = "\n" if region.interior and not region.interior.endswith("\n") else ""
    block = lead + "".join(chunk if chunk.endswith("\n") else chunk + "\n" for chunk in chunks)
    return shared_text[:region.end] + block + shared_text[region.end:]


def task_ids(chunks: Sequence[str]) -> List[str]:
    """The id each moved task's line carries in its window (the locator's rule), in order — a task
    line with none is moved all the same and has no id to list."""
    ids = [task_ids_on(chunk.split("\n", 1)[0], TASK_ID_SHAPE) for chunk in chunks]
    return [found[0] for found in ids if found]


# ---- which files ----------------------------------------------------------------------------------

def task_append_destinations(register: Register) -> List[str]:
    """The SHARED roles that file tasks (``is_task_append``), in register order — exactly one is a
    destination; the caller refuses none and several."""
    return [role for role, spec in register.items() if spec.get("scope") == "shared" and is_task_append(register, role)]


def arc_task_file(own: Register) -> Optional[TaskFile]:
    """The arc's own task file, from ONE arc's register (``instantiate``) — ``None`` when the register
    declares none."""
    return next((task for task in task_files(own) if task.spec["scope"] == "arc"), None)


# ---- the proof ------------------------------------------------------------------------------------

def prove_conserved(arc_before: str, arc_after: str, shared_before: str, shared_after: str, spec: Mapping) -> None:
    """Refuse (``NotConserved``) a move that breaks any clause of the module doc's proof."""
    gained = _appended_lines(shared_before, shared_after, spec)
    lost = _removed_lines(arc_before, arc_after)
    if Counter(gained) != Counter(lost):
        _bug(f"the lines the shared region gains are not the lines the arc's task file lost "
             f"(gained {len(gained)}, lost {len(lost)})")
    _require_markers_kept("the arc's task file", arc_before, arc_after)
    _require_markers_kept("the shared task file", shared_before, shared_after)
    left = task_lines(arc_after, marks=OPEN)
    if left:
        _bug(f"{len(left)} open task line(s) stay in the arc's task file ({left[0].group()!r} …)")
    if _done_lines(arc_before) != _done_lines(arc_after):
        _bug("done task line(s) moved out of the arc's task file — done tasks stay with the arc")


def _appended_lines(before: str, after: str, spec: Mapping) -> List[str]:
    """Clause (a): the lines appended to ``spec``'s region, bare — or a refusal when anything else of
    the shared file changed."""
    was, now = locate(dict(spec), before), locate(dict(spec), after)
    if (after[:now.start] != before[:was.start] or after[now.end:] != before[was.end:]
            or not now.interior.startswith(was.interior)):
        _bug("the shared task file would change outside its append region (or in the lines the region "
             "already held)")
    return [_bare(line) for line in _lines(now.interior)[len(_lines(was.interior)):]]


def _removed_lines(before: str, after: str) -> List[str]:
    """Clause (b): the whole lines ``before`` loses to become ``after``, bare — or a refusal when
    ``after`` is not ``before`` with whole lines removed."""
    remaining, removed = iter(_lines(after)), []
    pending = next(remaining, None)
    for line in _lines(before):
        if line == pending:
            pending = next(remaining, None)
        else:
            removed.append(_bare(line))
    if pending is not None:
        _bug("the arc's task file would do more than remove whole lines")
    return removed


def _require_markers_kept(what: str, before: str, after: str) -> None:
    """Clause (d)."""
    was, now = Counter(block_markers(before)), Counter(block_markers(after))
    if was != now:
        _bug(f"block markers of {what} would change: lost {sorted((was - now).elements())}, gained "
             f"{sorted((now - was).elements())}")


def _done_lines(text: str) -> Counter:
    return Counter(match.group() for match in task_lines(text, marks=DONE))


def _lines(text: str) -> List[str]:
    """``text``'s lines, each with its newline — split on ``\\n`` only (``str.splitlines`` also splits
    on form feeds and Unicode separators, which a task's text may hold)."""
    return _LINE.findall(text)


def _bare(line: str) -> str:
    return line[:-1] if line.endswith("\n") else line


def _bug(what: str) -> None:
    raise NotConserved(f"{what} — TOOL BUG in st-arc close: nothing was written. Report it with the "
                       f"arc's task file and the shared task file.")


# ---- what close prints ----------------------------------------------------------------------------

def arc_regions(own: Register, text_of: Callable[[str], Optional[str]]) -> List[ShownRegion]:
    """Every arc-scoped ``ref_block`` region of ONE arc's register, in register order, read from
    ``text_of(file)`` — the text close is about to commit, ``None`` for a file that does not exist."""
    return [_shown(role, spec, text_of(spec["file"])) for role, spec in own.items()
            if spec.get("scope") == "arc" and (spec.get("locator") or {}).get("type") == REF_BLOCK]


def _shown(role: str, spec: Mapping, text: Optional[str]) -> ShownRegion:
    if text is None:
        return ShownRegion(role, spec["file"], error=f"{spec['file']} does not exist")
    try:
        region = locate(dict(spec), text)
    except LocatorError as exc:
        return ShownRegion(role, spec["file"], error=str(exc))
    return ShownRegion(role, spec["file"], region.interior, region_base(region))
