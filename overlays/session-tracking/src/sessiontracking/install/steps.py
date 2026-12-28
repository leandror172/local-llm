"""What the install does at each placement — read first, written after (step 4.1; contract 3.6–3.9).

``plan_step`` READS a placement's file (``reads.bytes_or_none``, THE reader) and answers a ``Step``: the action
(``CREATE``, ``REPLACE``, ``ADD_BLOCK``, ``REPLACE_BLOCK`` or ``UNCHANGED``), the bytes to write, where (a file
reached through a symbolic link is written at its target; the link stays a link), the backup a replaced skill is
kept as, and the check's state — ``same``, ``differs`` or ``missing``. Which rules files are placements at all is
``reads.rules_plan``'s answer (ARC-D15's guard is its H2: a file a harness reads that holds the block is the one
that gets it); a new rules file starts with what the placement says (H3's ``@AGENTS.md``). **R1 — what the check calls ``same``, an install leaves; what it does not, an install changes:** ONE
comparison, line ends aside (``same_but_for_line_ends``), so a skill or a block that differs only in its line ends
is left as it is, with no ``.bak``. It refuses before anything is written: a path that should be a folder and is a
file, a file that is a folder (``StepRefusal``); a rules file it cannot edit (``rules.RulesRefusal``), or whose block
is of a LATER version than this package writes — never downgraded (H7); a tracking file that is not the starter's; a
file that is there and cannot be read (``reads.UnreadableFile``).

``write_step`` writes one planned step: a NEW file — the step's own, or a replaced skill's backup — after a last look
that nothing is there (something is: ``FileExistsError``, naming it), then through ``fileio.write_bytes``, temp and
rename; a changed one through ``fileio.write_bytes`` too. So a kill leaves the old state or the whole file, never
half of one under its name, the register included — what is left is a ``*.st-tmp``. A replaced skill is kept beside
itself as ``SKILL.md.bak``, else ``.bak-2``, ``.bak-3`` … — an earlier backup is never overwritten — its bytes read
as they are (a skill need not be UTF-8). An unchanged file is not touched, so a second run moves no mtime. Its
folders are made with ``Path.mkdir``; the reads here are of bytes (``fileio`` reads text only, its line ends made LF).
"""

from __future__ import annotations

import errno
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

from sessiontracking import fileio
from sessiontracking.install.placements import RULES, SKILL, Placement
from sessiontracking.install.reads import bytes_or_none
from sessiontracking.install.rules import VERSION, RulesRefusal, block_span, block_version, text_of, the_block, with_block

CREATE, REPLACE, ADD_BLOCK, REPLACE_BLOCK, UNCHANGED = "create", "replace", "add_block", "replace_block", "unchanged"
SAME, DIFFERS, MISSING = "same", "differs", "missing"
BACKUP = ".bak"


class StepRefusal(Exception):
    """A placement the install will not write; the message names the path."""


@dataclass(frozen=True)
class Step:
    placement: Placement
    action: str
    #: What ``--check`` answers for the placement.
    state: str
    #: Where the file is written: the placement's path, or its link's target.
    at: Path
    #: The bytes written; ``None`` when nothing is.
    data: Optional[bytes] = None
    #: Where a replaced skill is kept.
    backup: Optional[Path] = None


def plan_step(placement: Placement, wanted: bytes) -> Step:
    """The step for ``placement`` whose content is ``wanted`` (for a rules file, the rules text)."""
    _refuse_what_is_no_file(placement.path)
    at = _written_at(placement.path)
    current = bytes_or_none(at)
    if placement.kind == RULES:
        return _rules_step(placement, at, current, wanted.decode("utf-8"))
    if placement.kind == SKILL:
        return _skill_step(placement, at, current, wanted)
    return _tracking_step(placement, at, current, wanted)


def _rules_step(placement: Placement, at: Path, current: Optional[bytes], rules: str) -> Step:
    if current is None:
        return Step(placement, CREATE, MISSING, at, _new_rules_text(placement, rules, at).encode("utf-8"))
    text = text_of(current, at)
    span = block_span(text, at)
    _refuse_a_later_version(block_version(text, at), at)
    state = _block_state(text, span, rules)
    if state == SAME:
        return Step(placement, UNCHANGED, SAME, at)
    new = with_block(text, the_block(rules), at)
    return Step(placement, REPLACE_BLOCK if span else ADD_BLOCK, state, at, new.encode("utf-8"))


def _block_state(text: str, span, rules: str) -> str:
    """The check's answer for a rules file: its block against the package's, by the whole text, line ends aside."""
    if span is None:
        return MISSING
    return SAME if same_but_for_line_ends(text[span[0]:span[1]].encode("utf-8"), the_block(rules).encode("utf-8")) \
        else DIFFERS


def holds_todays_block(text: str, path: Path, rules: str) -> bool:
    """Whether the block ``text`` holds is this package's, by R1's one comparison (``_block_state``)."""
    return _block_state(text, block_span(text, path), rules) == SAME


def _new_rules_text(placement: Placement, rules: str, at: Path) -> str:
    """A new rules file: what the placement starts it with, then the block when it gets one."""
    return with_block(placement.start, the_block(rules), at) if placement.gets_block else placement.start


def _refuse_a_later_version(version: Optional[int], at: Path) -> None:
    """H7: a block of a later version than this package's is never written over."""
    if version is not None and version > VERSION:
        raise RulesRefusal(f"{at} holds v{version} of the session-tracking rules block, and this package writes "
                           f"v{VERSION}: update the package, and run again. It never writes an older block over a "
                           f"newer one.")


def _skill_step(placement: Placement, at: Path, current: Optional[bytes], wanted: bytes) -> Step:
    if current is None:
        return Step(placement, CREATE, MISSING, at, wanted)
    if same_but_for_line_ends(current, wanted):
        return Step(placement, UNCHANGED, SAME, at)
    return Step(placement, REPLACE, DIFFERS, at, wanted, backup=next_backup(at, os.path.lexists))


def _tracking_step(placement: Placement, at: Path, current: Optional[bytes], wanted: bytes) -> Step:
    if current is None:
        return Step(placement, CREATE, MISSING, at, wanted)
    if current == wanted:
        return Step(placement, UNCHANGED, SAME, at)
    raise StepRefusal(f"{at} is there and is not the starter's own file; the install writes over nothing in a "
                      f"tracking folder. Move it out and run again.")


def next_backup(path: Path, exists: Callable[[Path], bool]) -> Path:
    """Where a replaced ``path`` is kept: ``<name>.bak``, else ``.bak-2``, ``.bak-3`` … — the first that ``exists``
    says is free."""
    candidate, number = path.with_name(path.name + BACKUP), 1
    while exists(candidate):
        number += 1
        candidate = path.with_name(f"{path.name}{BACKUP}-{number}")
    return candidate


def _refuse_what_is_no_file(path: Path) -> None:
    """A placement's path must be a file or nothing, and the nearest of its folders that exists a folder."""
    if path.is_dir():
        raise StepRefusal(f"{path} is a folder; the install places a file there. Move it out and run again.")
    for folder in path.parents:
        if os.path.lexists(folder):
            if not folder.is_dir():
                raise StepRefusal(f"{folder} is a file, where the install needs a folder (for {path}). Move it out "
                                  f"and run again.")
            return


def _written_at(path: Path) -> Path:
    """Where ``path`` is written: its target when it, or a FOLDER on its way, is a symbolic link — the link stays a
    link (N4, check 4.1-4 V5); else ``path`` as spelled."""
    resolved = path.resolve()
    return path if resolved == path else resolved


def same_but_for_line_ends(current: bytes, wanted: bytes) -> bool:
    """R1 — THE comparison of the check and of the install alike: what it calls the same, an install leaves; what it
    does not, an install changes. CRLF and LF are one line end."""
    return current.replace(b"\r\n", b"\n") == wanted.replace(b"\r\n", b"\n")


# ---- writing ----------------------------------------------------------------------------------------------------

def write_step(step: Step) -> None:
    """Write one planned step (see the module doc); an unchanged file is not touched."""
    if step.data is None:
        return
    step.at.parent.mkdir(parents=True, exist_ok=True)
    if step.backup is not None:
        write_new_file(step.backup, step.at.read_bytes())
    if step.action == CREATE:
        write_new_file(step.at, step.data)
    else:
        fileio.write_bytes(step.at, step.data)


def write_new_file(path: Path, data: bytes) -> None:
    """A new file: a last look that nothing is there — something is: ``FileExistsError``, naming it — then
    ``fileio.write_bytes`` (temp, then rename), so a kill leaves no part of it under its name."""
    if os.path.lexists(path):
        raise FileExistsError(errno.EEXIST, "is there now, where the install found nothing; it writes over nothing it "
                              "did not plan to", str(path))
    fileio.write_bytes(path, data)
