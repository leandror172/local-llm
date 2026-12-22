"""Tasks under register schema 2: the ids a handoff files, and the tasks it checks off (session-arcs
step 1.7; ARC-D5, ARC-D6 item 5, AB-D21).

**A filed task's id (AB-D21 (1)).** The author writes ``KEY-N``; this module checks it, at stage and
at promote. Every task line a task-append block adds — open or done — carries exactly ONE id in its
first ``TASK_ID_WINDOW`` characters, read by the checkoff locator's own rule (``locator.task_ids_on``:
one definition, so what is filed is what a checkoff finds). ``KEY`` is the filing session's — the
arc's key, also for a task filed to the shared file (ARC-D6 item 5: the id no longer names its file);
the register's ``task_key`` outside any arc. The id is on no task line, open or done, of ANY task
file, and not twice in the payload. Only the ids a handoff ADDS are checked: existing files already
repeat ids (llm holds four) and are not refused for it. Gaps in N are allowed.

**A checkoff (AB-D21 (4)).** Its id is looked for in EVERY task file — the shared one and each arc's,
another arc's included; exactly one open line overall is flipped, in whichever file holds it. None,
and more than one, are refusals of their own. Nothing here asks for a role by NAME (AB-D21 (3)).

**Which task files exist (AB-D21 (5)).** An arc folder with no task file is passed over by both
scans, and a task filed to it is refused, naming ``st-arc start`` (1.8), which creates it. A missing
SHARED task file is refused whenever the handoff works tasks at all: declared and absent, it is a
broken register, and both scans would pass over it in silence.

A ``TaskRefusal`` is the payload's to fix; a ``TaskFilesRefusal`` the task files'. Neither writes.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, List, Mapping, Sequence, Tuple

from sessiontracking.register import Register, RegistryError, TaskFile, every_task_file, is_task_append
from sessiontracking.register.locator import (
    TASK_ID_WINDOW, names_task, open_task_lines_naming, task_ids_on, task_lines,
)
from sessiontracking.register.schema import TASK_KEY_PATTERN

#: A task id: a key — an arc's (ARC-D13) or a register's ``task_key`` — then ``-`` and a number.
TASK_ID_SHAPE = rf"{TASK_KEY_PATTERN.pattern}-[0-9]+"
#: What creates an arc's task file (session-arcs step 1.8).
CREATES_AN_ARC = "st-arc start"

TextOf = Callable[[str], str]


class TaskRefusal(Exception):
    """The payload files or checks off a task the task files cannot take; the message says what to
    write instead."""
    kind = "payload"


class TaskFilesRefusal(Exception):
    """The task files are in no state to file a task to or find one in; fix them, commit, and hand
    off again."""
    kind = "tracking"


@dataclass(frozen=True)
class FiledTask:
    """One task line a payload adds, and the id it carries."""

    role: str
    line: str
    task_id: str


# ---- the task files on disk -----------------------------------------------------------------------

def arcs_on_disk(base: Path, register: Register) -> List[str]:
    """The folder names under the layout's arcs folder, sorted — every arc this checkout holds."""
    folder = base / register.layout.arcs
    return sorted(entry.name for entry in folder.iterdir() if entry.is_dir()) if folder.is_dir() else []


def existing_task_files(base: Path, loaded: Register) -> List[TaskFile]:
    """Every task file a checkoff may reach and the uniqueness check reads: the shared one — refused
    when it is missing — then each arc's that exists. ``loaded`` is the register AS LOADED."""
    try:
        every = every_task_file(loaded, arcs_on_disk(base, loaded))
    except RegistryError as exc:
        raise TaskFilesRefusal(
            f"{loaded.layout.arcs}/ holds a folder whose name cannot be an arc's ({exc}) — every "
            f"arc's task file is searched, so rename or remove it, then hand off again.") from exc
    for task in every:
        if task.spec["scope"] == "shared":
            require_task_file(base, task.file, task.role, arc=None)
    return [task for task in every if (base / task.file).is_file()]


def require_task_file(base: Path, file: str, role: str, *, arc) -> None:
    """Refuse, before anything reads it, a task file that is not there: ``arc`` is the arc whose file
    it is, ``None`` for the shared one."""
    if (base / file).is_file():
        return
    if arc is None:
        raise TaskFilesRefusal(
            f"the shared task file {file} (role '{role}') does not exist — the uniqueness check and "
            f"the checkoff search would pass over it in silence. Create it and commit it, or remove "
            f"the role from the register; then hand off again.")
    raise TaskFilesRefusal(
        f"role '{role}' files tasks into {file}, which does not exist — arc '{arc}''s task file "
        f"is created with the arc, by `{CREATES_AN_ARC}`. File the task to the shared task file, or "
        f"create {file} and commit it; then hand off again.")


# ---- filing ---------------------------------------------------------------------------------------

def filed_tasks(register: Register, blocks: Mapping[str, str], key: str, arc) -> List[FiledTask]:
    """The tasks the payload's task-append blocks file, each line's id checked against ``key`` — the
    filing session's (``arc`` names whose, ``None`` outside any arc). Refuses an id filed twice."""
    filed = [task for role, content in blocks.items() if is_task_append(register, role)
             for task in _tasks_in_block(register[role]["file"], role, content, key, arc)]
    _refuse_filed_twice(filed)
    return filed


def refuse_ids_taken(filed: Sequence[FiledTask], book: Sequence[TaskFile], text_of: TextOf) -> None:
    """Refuse a filed id that any task line — open or done — of any task file in ``book`` names."""
    for task in filed:
        holders = [held.file for held in book if _any_line_names(text_of(held.file), task.task_id)]
        if holders:
            raise TaskRefusal(
                f"task {task.task_id} is already on a task line in {', '.join(holders)} — an id is "
                f"never reused, a done task's included. Pick an N no task file holds yet.")


def _tasks_in_block(file: str, role: str, content: str, key: str, arc) -> List[FiledTask]:
    lines = [match.group() for match in task_lines(content)]
    if not lines:
        raise TaskRefusal(
            f"role '{role}' files tasks into {file}, but its block holds no task line — a task is a "
            f"line starting `- [ ] ` (no indent) with its id `{key}-<N>` in the first "
            f"{TASK_ID_WINDOW} characters. Write the tasks that way, or move the text to a role "
            f"that does not file tasks.")
    return [FiledTask(role, line, _id_of_new_task(role, line, key, arc)) for line in lines]


def _id_of_new_task(role: str, line: str, key: str, arc) -> str:
    ids = task_ids_on(line, TASK_ID_SHAPE)
    if not ids:
        raise TaskRefusal(
            f"role '{role}': task line {line!r} carries no task id in its first {TASK_ID_WINDOW} "
            f"characters — write it `- [ ] {key}-<N> …`, N a number no task file holds yet: the id "
            f"must sit where a checkoff looks for it.")
    if len(ids) > 1:
        raise TaskRefusal(
            f"role '{role}': task line {line!r} carries {len(ids)} task ids in its first "
            f"{TASK_ID_WINDOW} characters ({', '.join(ids)}) — a checkoff of any of them would find "
            f"this line. Keep its own id there and move the others past character {TASK_ID_WINDOW}.")
    if _key_of(ids[0]) != key:
        raise TaskRefusal(
            f"role '{role}': task {ids[0]} is filed with key {_key_of(ids[0])}, but this session "
            f"files under {key} — {_whose_key(arc)}. Write `{key}-<N>`.")
    return ids[0]


def _whose_key(arc) -> str:
    if arc is None:
        return "the register's task_key, for a session outside any arc"
    return f"the key of arc '{arc}' (its arc.yaml), also for a task filed to the shared file"


def _key_of(task_id: str) -> str:
    return task_id.rsplit("-", 1)[0]


def _refuse_filed_twice(filed: Sequence[FiledTask]) -> None:
    counts = Counter(task.task_id for task in filed)
    for task_id, count in counts.items():
        if count > 1:
            roles = ", ".join(task.role for task in filed if task.task_id == task_id)
            raise TaskRefusal(
                f"task {task_id} is filed twice in this payload (roles {roles}) — an id names one "
                f"task; give the second its own N.")


def _any_line_names(text: str, task_id: str) -> bool:
    return any(names_task(match.group(), task_id) for match in task_lines(text))


# ---- checking off ---------------------------------------------------------------------------------

def holder_of(task_id: str, book: Sequence[TaskFile], text_of: TextOf,
              filed: Sequence[FiledTask]) -> TaskFile:
    """The ONE task file in ``book`` with an open line naming ``task_id``. Refuses a task this same
    payload files, an id open nowhere, and an id open more than once — in one file or in several."""
    if task_id in {task.task_id for task in filed}:
        raise TaskRefusal(
            f"checkoff {task_id} is a task this same payload files — file a task that is already "
            f"done as `- [x] {task_id} …`, and drop it from checkoffs.")
    if not book:
        raise TaskRefusal(
            f"checkoff {task_id}: there is no task file to search — the register declares no shared "
            f"one (write_mode checkoff), and no arc folder holds its own.")
    found = _open_lines_by_file(task_id, book, text_of)
    if not found:
        raise TaskRefusal(
            f"checkoff {task_id} matches no open task line in any task file "
            f"({', '.join(task.file for task in book)}) — an open task line starts `- [ ] ` with the "
            f"id in its first {TASK_ID_WINDOW} characters. Already checked off, or misspelled?")
    return _the_one(task_id, found)


# ---- what `st-handoff --draft` names (step 4.2; AB-D37): ids the rules above accept ------------------------------

def next_free_id(key: str, book: Sequence[TaskFile], text_of: TextOf) -> str:
    """The id a task filed under ``key`` takes next: one past the highest ``key-N`` on any task line, open or done,
    of any file in ``book`` — confirmed by ``refuse_ids_taken`` itself, so the rule that judges it names it."""
    taken = [int(task_id.rsplit("-", 1)[1]) for task in book for line in task_lines(text_of(task.file))
             for task_id in task_ids_on(line.group(), TASK_ID_SHAPE) if _key_of(task_id) == key]
    number = max(taken, default=0) + 1
    while True:
        try:
            refuse_ids_taken([FiledTask("", "", f"{key}-{number}")], book, text_of)
            return f"{key}-{number}"
        except TaskRefusal:
            number += 1


def usable_open_ids(book: Sequence[TaskFile], text_of: TextOf) -> List[str]:
    """Every open task line's OWN id — the first id the checkoff locator reads on it (``task_ids_on``), as filing
    reads a line's id — that a checkoff can use (``holder_of`` finds exactly one open line naming it), sorted. An id
    an open line only mentions after its own (a done task's, say) is not listed: its checkoff would tick that line."""
    own = {ids[0] for task in book for line in task_lines(text_of(task.file), marks=" ")
           for ids in [task_ids_on(line.group(), TASK_ID_SHAPE)] if ids}
    return sorted(task_id for task_id in own if _holds_one(task_id, book, text_of))


def _holds_one(task_id: str, book: Sequence[TaskFile], text_of: TextOf) -> bool:
    try:
        holder_of(task_id, book, text_of, [])
        return True
    except TaskRefusal:
        return False


def _open_lines_by_file(task_id: str, book: Sequence[TaskFile], text_of: TextOf) -> List[Tuple[TaskFile, int]]:
    """``(task file, how many of its open lines name task_id)`` for each file with at least one."""
    counts = [(task, len(open_task_lines_naming(text_of(task.file), task_id))) for task in book]
    return [(task, count) for task, count in counts if count]


def _the_one(task_id: str, found: List[Tuple[TaskFile, int]]) -> TaskFile:
    total = sum(count for _, count in found)
    if total > 1:
        where = ", ".join(f"{task.file} ({count})" for task, count in found)
        raise TaskRefusal(
            f"checkoff {task_id} matches {total} open task lines: {where} — an id names one task, so "
            f"the checkoff cannot choose. Remove or renumber the copies (commit that), then hand "
            f"off again.")
    return found[0][0]
