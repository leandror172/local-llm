"""The handoff under register schema 2: arcs and session entries (session-arcs step 1.6; ARC-D5,
ARC-D6, ARC-D12, AB-D15, AB-D18, AB-D19, AB-D20).

A path BESIDE the schema-1 transaction (``orchestrator.run_handoff``), which runs in five repos and
does not move. ``st-handoff`` dispatches on the register's schema.

What differs from schema 1:

- **Where it may run** (``resolve``). A handoff names its arc with ``--arc``, or names none. For an
  arc: the checkout must be on the arc's bound branch, and the arc open. For none: the checkout must
  be on a branch — and not one an OPEN arc is bound to, where a forgotten ``--arc`` would mint an
  ``sN`` and leave a gap in the arc's entries (AB-D19 (2)). The detached-HEAD check comes BEFORE the
  arc's ``arc.yaml`` is read: on a detached checkout the file may not be there, and "no such file"
  would hide the cause. **An arc that has moved on elsewhere is refused last (AB-D23)** — this
  checkout's ``arc.yaml`` can say open and bound here long after a ``bind`` or ``close`` on another
  branch, so the other refs are read (``arcs.elsewhere`` — the arc's one file on every ref, never
  fetched; ``st-arc close`` and ``bind`` ask the same question).
- **The session entry is a NEW FILE**, where schema 1 prepends to ``session-log.md``. So it passes
  through no locate / apply / verify: this module checks its text for block markers itself, creates
  it exclusively, and removes it on rollback — ``restore_head`` aborts on a path git does not know.
- **The number is minted at promote** (ARC-D12): an arc's from its highest entry file, a no-arc one
  from ``sessions/LATEST``. Uniqueness is of the NUMBER, not the file name: with a stale ``LATEST``
  and another title, ``144-bar.md`` would be created beside ``144-foo.md`` — two ``s144``.
- **An arc's ``arc.yaml`` records the harvest boundary** (AB-D19 (5)): ``last_handoff_head`` is the
  HEAD this handoff commits on top of. A commit cannot hold its own id.
- **The commit carries its run** — a ``Handoff-Run: <handle>`` trailer (AB-D20 (4)) — so a promote
  repeated after a crash finds its own commit, and a new handoff that reuses a title is not mistaken
  for one already made (schema 1 matches the TITLE in the last five subjects).
- **Tasks (step 1.7; AB-D21)** — ``handoff/tasks.py``: a filed task's id is checked, and a checkoff
  is looked for in EVERY task file, another arc's included. So the region edits are collected HERE
  (``_collect``), beside schema 1's ``_collect_edits`` — which finds the checkoff role by its NAME —
  and a checkoff's file is known only after the search: the precondition guards every task file
  when the payload works tasks, and what is committed and rolled back is what was written. An
  append and a checkoff landing in one file are applied and verified in ONE pass.
- **An amend is a regions-only handoff (step 1.7; AB-D21 (6))** — ``check_amend`` / ``amend``,
  beside ``check`` / ``run``. It files tasks and checks tasks off, and writes nothing else: no entry,
  no number, no ``LATEST``, and NOT ``arc.yaml`` — the arc's harvest boundary stays where its last
  handoff put it, so work committed between that handoff and the amend is still the next harvest's.
  Its commit is titled by the NEWEST entry's handle (``… session P3#3 — amend``), read at promote,
  and carries the run's trailer like any other; with no entry yet to name, it is refused. It runs
  where a handoff runs: ``resolve`` and the same precondition, ``sessions/`` and ``arc.yaml``
  included — the amend reads them for its handle and its filing key. Everything it writes is a file
  git knows (the precondition proved it clean), so its rollback restores them and removes nothing.
- **A sync tool's conflicted copy of a file this handoff uses refuses it (step 3.3; AB-D28)** —
  ``admit``, right after ``resolve``: a copy of a shared file, of any file of this arc (outside an
  arc: of the no-arc ``sessions/``), or of another arc's task file that a checkoff of this payload
  would edit (AB-D28 (5)). Every other copy is a warning in the JSON result. What a copy is, and the
  sentences, are ``conflicts``'. ``run`` and ``amend`` are handed a target already admitted.
- No rotation, no header fields.
"""

from __future__ import annotations

import datetime
import re
import subprocess
from collections import Counter
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

from sessiontracking import fileio
from sessiontracking.arc import ArcError, ArcMeta, load_arc, write_arc
# `arcs.elsewhere` and `arcs.keys` import nothing from `handoff`: no cycle (`arcs.lifecycle`, which
# does, is not imported).
from sessiontracking.arcs.elsewhere import leftover, news_elsewhere, says, short
from sessiontracking.arcs.keys import NOT_FETCHED
from sessiontracking.console import on_one_line
from sessiontracking.conflicts import (
    ConflictedCopy, CopiesUnknown, conflicted_copies, owners_a_handoff_uses, partition, refusal_sentence, warnings_of,
)
from sessiontracking.entry import (
    LATEST, Entry, EntryError, dump_entry, entry_stem, handle_for, highest_number, latest_number, render_body,
    what_is_no_entry,
)
from sessiontracking.handoff.guards import (
    BranchError, check_arc_on_a_branch, check_bound_branch, check_on_a_branch,
)
# The region half of a handoff reuses schema 1's pieces as they are — locate, the stale-base check,
# apply, verify, the clean-tree precondition — but not its collector (`_collect`, below). `verify` is
# called through the module: the one verify both transactions run, which a test can make fail.
from sessiontracking.handoff import orchestrator, tasks
from sessiontracking.handoff.orchestrator import (
    StaleBaseError, _absolute, _apply_all, _enrich, _normalize_block, _precondition, _require_fresh_base,
    _target_of, _write_all,
)
from sessiontracking.handoff.gitio import StoreError, paths_listed, porcelain_names
from sessiontracking.handoff.payload import HandoffPayload, PayloadError, parse, validate
from sessiontracking.handoff.runlog import RegionEdit, RunReport, write_report
from sessiontracking.handoff.verifier import VerifyError, block_markers
from sessiontracking.register import (
    LocatorError, Region, Register, RegistryError, arc_metadata_file, arc_sessions_folder, instantiate,
    is_task_append, locate, region_base, shared_sessions_folder,
)
from sessiontracking.register.schema import ARC_FILE
from sessiontracking.roots import Roots, unread_register_warnings

#: The commit trailer that carries the run's handle.
TRAILER = "Handoff-Run"
#: Every handoff commit's subject starts with this, under both schemas (AB-D19 (4)): the legacy
#: harvest boundary, and an older engine reading a branch that holds schema-2 handoffs, match on it.
SUBJECT_PREFIX = "chore(session-handoff): session "
NOT_MINTED = "(minted at promote)"
#: What an amend's commit says where a handoff's says its title (AB-D21 (6)).
AMEND_TITLE = "amend"


class ArcRefusal(Exception):
    """The arc this handoff names — or failed to name — cannot take it; the message says what to do."""


class TrackingRefusal(Exception):
    """The tracking files are in a state no number can be minted from; fix them, then hand off."""
    kind = "tracking"


class NothingToAmend(TrackingRefusal):
    """An amend with no entry for its commit to name: nothing has been handed off here yet."""


class ConflictRefusal(TrackingRefusal):
    """A sync tool's conflicted copy of a file this handoff uses lies beside it (session-arcs step 3.3) — or
    git could not say whether a file that looks like one is tracked."""


class EntryDefect(Exception):
    """The payload would produce an entry this package refuses to write."""
    kind = "payload"


class MarkerInNewText(Exception):
    """A block marker the author wrote into a region's new text or a task line (T-227 (c)): the author's to name in
    words — found before ``verify``, whose marker count stays the net for the tool's own faults."""
    kind = "payload"


class Refused(Exception):
    """A refusal before anything is written, as ``st-handoff`` answers it: its JSON ``status``, its ``reason`` and its
    exit code — the stage's validation and admission, and ``st-handoff --draft``'s own questions."""

    def __init__(self, status: str, reason: str, exit_code: int):
        super().__init__(reason)
        self.status, self.reason, self.exit_code = status, reason, exit_code

    def answer(self) -> dict:
        return {"status": self.status, "reason": self.reason}


def now() -> datetime.datetime:
    """This moment, with the machine's UTC offset."""
    return datetime.datetime.now().astimezone()


@dataclass(frozen=True)
class Target:
    """Where one schema-2 handoff writes: resolved, and allowed to."""

    arc: Optional[str]            # the arc's FOLDER name; None outside any arc
    meta: Optional[ArcMeta]
    register: Register            # this arc's register (its {arc} segments filled), or the register
    base: Path                    # the tracking root — what `file:` paths and the layout hang off
    sessions: Path                # the folder this handoff's entry goes in
    arc_file: Optional[Path]
    loaded: Register              # the register AS LOADED: what every arc's task file is found from

    @property
    def latest(self) -> Optional[Path]:
        """``sessions/LATEST`` — outside an arc only (an arc has one writer; AB-D20 (2))."""
        return None if self.arc else self.sessions / LATEST


# ---- where a handoff may run ---------------------------------------------------------------------

def resolve(roots: Roots, register: Register, arc: Optional[str], branch: Optional[str], *, git) -> Target:
    """The target of a handoff for ``arc`` (``None``: outside any arc) from a checkout on ``branch``
    (``None``: detached); ``git`` — the PROJECT's adapter — reads the other refs, which an external
    root never asks. Raises ``BranchError`` or ``ArcRefusal``. Called at stage AND at promote — an
    amend's included."""
    base = roots.tracking
    if arc is None:
        check_on_a_branch(branch)
        _refuse_a_forgotten_arc(base, register, branch)
        return Target(None, None, register, base, base / shared_sessions_folder(register), None, register)
    check_arc_on_a_branch(branch, arc=arc)  # before arc.yaml is read
    try:
        own = instantiate(register, arc)
        arc_file = base / arc_metadata_file(register, arc)
        sessions = base / arc_sessions_folder(register, arc)
    except RegistryError as exc:
        raise ArcRefusal(str(exc)) from exc
    try:
        meta = load_arc(arc_file)
    except ArcError as exc:
        raise ArcRefusal(
            f"arc '{arc}': {exc}. --arc takes the arc's FOLDER name; and its folder is on the arc's "
            f"own branch — is this checkout on it?") from exc
    if meta.status != "open":
        raise ArcRefusal(
            f"arc '{arc}' is closed ({arc_file}). Closing moved its open tasks to the shared file; "
            f"if the arc really continues, set `status: open` there and commit it, then hand off again.")
    check_bound_branch(meta, branch, arc=arc)
    # AB-D23 is NOT asked under an external root (AB-D25): one shared folder holds ONE record of each
    # arc, and no ref of the project holds another — there is nothing elsewhere to have moved on.
    if not roots.is_external:
        _refuse_an_arc_moved_on_elsewhere(git, arc, meta, arc_file)
    return Target(arc, meta, own, base, sessions, arc_file, register)


def admit(payload: HandoffPayload, roots: Roots, register: Register, arc: Optional[str], branch: Optional[str], *,
          git) -> Tuple[Target, Tuple[str, ...]]:
    """``(the target, the warnings)`` of a handoff of ``payload`` that may run here: ``resolve``, then the
    conflicted copies. Raises what ``resolve`` raises, and ``ConflictRefusal``. Called at stage AND at promote —
    an amend's included. A register the checkout holds and does not read is said first
    (``roots.unread_register_warnings``; AB-D33 (1))."""
    target = resolve(roots, register, arc, branch, git=git)
    return target, unread_register_warnings(roots, register) + _conflict_warnings(target, payload)


# ---- the stage's own check, which `st-handoff --draft` runs too (step 4.2; AB-D37) -------------------------------

@dataclass(frozen=True)
class Admitted:
    """A payload that parsed, validated and may run here: its blocks left as they were already dropped."""

    payload: HandoffPayload
    target: Target
    warnings: Tuple[str, ...]


def admitted(text: str, roots: Roots, register: Register, arc: Optional[str], *, amend: bool, git) -> Admitted:
    """``text`` as the stage takes it: parsed, validated, its left-out blocks dropped (``without_left_out``), and
    admitted where ``git`` — the PROJECT's adapter — says the checkout is. Raises ``Refused`` in the stage's words."""
    try:
        payload = parse(text, schema=2)
    except PayloadError as exc:
        raise Refused("validation_failed", str(exc), 2) from exc
    errors = validate(payload, register, amend=amend, arc=arc)
    if errors:
        raise Refused("validation_failed", "; ".join(errors), 2)
    payload = without_left_out(payload, register)
    try:
        target, warnings = admit(payload, roots, register, arc, git.current_branch(), git=git)
    except (BranchError, ArcRefusal, ConflictRefusal) as exc:
        raise Refused(status_of(exc), str(exc), 1) from exc
    return Admitted(payload, target, warnings)


def checked(found: Admitted, *, amend: bool) -> RunReport:
    """The stage's in-memory check of an admitted payload — ``check`` or ``check_amend``. Writes nothing; raises what
    the promote would report."""
    if amend:
        newest, edits = check_amend(found.target, found.payload)
        return RunReport(0, False, False, "", True, edits, entry=newest)
    edits = check(found.target, found.payload, clock=now)
    return RunReport(0, False, False, "", True, edits, entry=NOT_MINTED)


def left_out(payload: HandoffPayload, register: Register) -> Tuple[str, ...]:
    """The roles whose block is LEFT AS IT WAS (AB-D36 (1)): a replace block whose text as parsed hashes, as
    ``locator.region_base`` hashes, to its own header's base; an append block that holds nothing but blank lines."""
    return tuple(role for role, content in payload.blocks.items()
                 if role in register and _is_left_as_it_was(register[role], content, payload.bases.get(role)))


def _is_left_as_it_was(spec: dict, content: str, base: Optional[str]) -> bool:
    if spec.get("write_mode") == "append":
        return not content.strip()
    return spec.get("write_mode") == "replace" and base is not None and _base_of(content) == base


def _base_of(text: str) -> str:
    """``text``'s base, by the one definition (``region_base``) — as if it were a region's interior."""
    return region_base(Region("ref_block", "replace", 0, len(text), interior=text))


def without_left_out(payload: HandoffPayload, register: Register) -> HandoffPayload:
    """``payload`` without its left-out blocks (``left_out``) — dropped before ANY set of files is computed from it,
    so nothing is written, checked for a stale base or guarded for them. ``raw`` is kept: it is the run's input.md."""
    dropped = left_out(payload, register)
    return replace(payload, blocks={role: text for role, text in payload.blocks.items() if role not in dropped},
                   bases={role: base for role, base in payload.bases.items() if role not in dropped})


# ---- the files a handoff writes, and which of them git holds uncommitted (T-227 (a); AB-D37 (3)) -----------------

def writable_paths(target: Target) -> List[Path]:
    """Every path a handoff of ``target``'s arc — or of no arc — could write: each block file of each role it can
    name, each task file, its sessions folder, the arc's ``arc.yaml``."""
    roles = [spec for spec in target.register.values() if target.arc is not None or spec.get("scope") != "arc"]
    files = {spec["file"] for spec in roles} | {task.file for task in tasks.existing_task_files(target.base,
                                                                                                target.loaded)}
    paths = [*_absolute(target.base, sorted(files)), target.sessions]
    return paths + ([target.arc_file] if target.arc_file else [])


@dataclass(frozen=True)
class Uncommitted:
    """What ONE ``git status`` over a handoff's files found: the repository asked (the project, or the store), the
    paths asked that git lists (``gitio.paths_listed``), and git's own names for what it lists, from that
    repository's top, as git spells them (``gitio.porcelain_names``) — the names a sentence prints, so `git -C
    <repository> add <name>` takes them as printed, whatever the spelling the paths were asked in (C4), one holding a
    space in double quotes (4.2-10, a8)."""

    repository: Path
    paths: Tuple[Path, ...] = ()
    names: Tuple[str, ...] = ()

    def said(self) -> str:
        """``in <repository>: <names>``."""
        shown = [f'"{name}"' if " " in name else name for name in self.names]
        return f"in {self.repository}: {', '.join(shown)}"


def uncommitted(git, paths: List[Path]) -> Uncommitted:
    """What git holds uncommitted among ``paths`` — ONE ``git status`` over them all, the precondition's own question
    (``uncommitted_lines``, of which ``is_clean`` asks whether it is empty). No path, no question. Raises
    ``StoreError`` as ``is_clean`` does — and, in git's own words, when git cannot answer (a damaged index), so that
    a draft warns and a stage refuses where neither is at fault (4.2-10, mend 6)."""
    repository = Path(git.repo_root)
    if not paths:
        return Uncommitted(repository)
    try:
        lines = git.uncommitted_lines(paths)
    except subprocess.CalledProcessError as exc:
        raise StoreError(f"git status gives no answer in {repository}: {on_one_line(exc.stderr or str(exc))}") from exc
    return Uncommitted(repository, tuple(paths_listed(paths, lines, repository)), tuple(porcelain_names(lines)))


def refuse_uncommitted(git, found: Admitted) -> None:
    """T-227 (a): the stage refuses over the files ITS payload writes — the set the promote's ``_guarded`` takes —
    naming each uncommitted one from the repository that holds it, before anything is staged. Raises ``Refused``."""
    try:
        dirty = uncommitted(git, _guarded(found.target, found.payload))
    except tasks.TaskFilesRefusal as exc:
        raise Refused(status_of(exc), str(exc), 1) from exc
    except StoreError as exc:
        raise Refused("failed", f"precondition: {exc}", 1) from exc
    if dirty.paths:
        raise Refused("failed", f"precondition: tracking files have uncommitted changes {dirty.said()} — commit them "
                                f"there (or restore them), then stage again. No tracking file was written; the "
                                f"payload is where it was.", 1)


def _conflict_warnings(target: Target, payload: HandoffPayload) -> Tuple[str, ...]:
    """What the handoff says of the conflicted copies it does not stop for: those of another arc's files it does
    not edit, or of the no-arc sessions' when it is an arc's. Refuses for one of a file it uses (AB-D28 (3), (5))."""
    try:
        copies = conflicted_copies(target.base, target.loaded)
    except CopiesUnknown as exc:
        raise ConflictRefusal(str(exc)) from exc
    owners = owners_a_handoff_uses(target.arc, copies, target.base, target.loaded)
    elsewhere = partition(copies, owners=owners)[1]
    refusing, others = partition(copies, owners=owners, files=_files_ticked(target, payload, elsewhere))
    if refusing:
        raise ConflictRefusal(refusal_sentence(refusing))
    return warnings_of(others)


def _files_ticked(target: Target, payload: HandoffPayload, copies: List[ConflictedCopy]) -> List[Path]:
    """The task files this payload's checkoffs would edit, looked for as ``_collect`` looks for them — but only where
    one of ``copies`` (none of a file the handoff uses anyway) is of a task file: else none, and no file is read
    twice. A search that cannot end — refused, or a file that cannot be read — names none here: the handoff's own
    search comes next and says why."""
    try:
        book = tasks.existing_task_files(target.base, target.loaded) if payload.checkoffs and copies else []
        if not partition(copies, files=[target.base / task.file for task in book])[0]:
            return []
        texts, filed = _Texts(target.base), _filed(target, payload)
        return [target.base / tasks.holder_of(task_id, book, texts, filed).file for task_id in payload.checkoffs]
    except (tasks.TaskRefusal, tasks.TaskFilesRefusal, OSError, UnicodeDecodeError):
        return []


def _refuse_an_arc_moved_on_elsewhere(git, arc: str, meta: ArcMeta, arc_file: Path) -> None:
    """AB-D23: refuse when some ref holds a record of THIS arc that is news here — it differs from
    this checkout's in ``status`` or ``branch``, in a commit HEAD's history lacks. The rule, what it
    reads and what it costs are ``arcs.elsewhere``'s; ``st-arc close`` and ``bind`` ask the same."""
    news = news_elsewhere(git, arc_file, meta)
    if news:
        raise ArcRefusal(_moved_on(arc, news))


def _moved_on(arc: str, news) -> str:
    return (f"arc '{arc}' has moved on elsewhere: {says(news)} — a change this branch's history lacks. A "
            f"handoff here would mint the arc's next entry on a branch it has left. Merge "
            f"`{short(news[0][0])}` into this branch first, then hand off from where the arc is; if "
            f"the arc really continues here, bind it here after that merge (`st-arc bind {arc}`; a "
            f"closed arc is first reopened, `status: open`). {leftover(news)} ({NOT_FETCHED}.)")


def _refuse_a_forgotten_arc(base: Path, register: Register, branch: str) -> None:
    """A handoff that names no arc, on a branch an OPEN arc is bound to (AB-D19 (2)). An arc whose
    ``arc.yaml`` cannot be read refuses too: it cannot be shown not to be bound here."""
    arcs = base / register.layout.arcs
    if not arcs.is_dir():
        return
    for folder in sorted(arcs.iterdir()):
        arc_file = folder / ARC_FILE
        if not arc_file.is_file():
            continue
        try:
            meta = load_arc(arc_file)
        except ArcError as exc:
            raise ArcRefusal(
                f"{exc} — it cannot be read, so it cannot be shown NOT to be bound to branch "
                f"'{branch}'. Fix the file; a handoff outside any arc waits for it.") from exc
        if meta.status == "open" and meta.branch == branch:
            raise ArcRefusal(
                f"branch '{branch}' is bound to the open arc '{folder.name}' — a handoff without "
                f"--arc would write a no-arc session and leave a gap in the arc's entries. Pass "
                f"`--arc {folder.name}`; work that is not the arc's is handed off from another branch.")


# ---- the entry ------------------------------------------------------------------------------------

def next_number(target: Target) -> int:
    """The number this handoff's entry takes. Raises ``TrackingRefusal`` when ``LATEST`` cannot be
    trusted: unreadable (an unresolved merge), or behind an entry file already in the folder — or when
    the file it would be counted from is no entry (T-282)."""
    taken = highest_number(target.sessions)
    if target.latest is None:
        _refuse_a_count_from_no_entry(target.sessions, taken)
        return taken + 1
    try:
        number = latest_number(target.latest) + 1
    except EntryError as exc:
        raise TrackingRefusal(str(exc)) from exc
    if taken >= number:
        _refuse_a_count_from_no_entry(target.sessions, taken)
        raise TrackingRefusal(
            f"{target.latest} names entry {number - 1}, but {target.sessions} already holds an entry "
            f"numbered {taken} — LATEST is stale (a merge, or a hand edit). Minting {number} would "
            f"give two sessions one handle. Write the newest entry's file name, without .md, in "
            f"LATEST, commit it, and hand off again.")
    return number


def _refuse_a_count_from_no_entry(sessions: Path, highest: int) -> None:
    """Refused, not passed over: were the file a damaged ENTRY, its number would be minted twice (ruled 2026-12-29)."""
    found = what_is_no_entry(sessions, highest)
    if found:
        name, why = found
        raise TrackingRefusal(
            f"{sessions / name} is named as session entry {highest} and is none ({why}) — it would pass "
            f"for the newest one there, which later numbers follow. If it is no entry, move it out of {sessions}; if it "
            f"is one, mend it. Commit that, and hand off again.")


def build_entry(target: Target, payload: HandoffPayload, number: int,
                clock: Callable[[], datetime.datetime]) -> Tuple[Path, Entry, str]:
    """``(path, entry, text)`` for this handoff's entry, numbered ``number``. Raises ``EntryDefect``
    for text the entry may not hold — above all a block marker, which nothing else would check:
    the entry is a new file, outside every region ``verify`` counts markers in."""
    try:
        entry = Entry(
            handle=handle_for(target.meta.key if target.meta else None, number),
            title=payload.session_title.strip(),
            written=_to_the_second(clock()),
            summary=payload.entry.summary,
            body=render_body(payload.entry),
        )
        stem = entry_stem(number, entry.title)
    except EntryError as exc:
        raise EntryDefect(str(exc)) from exc
    text = dump_entry(entry)
    markers = block_markers(text)
    if markers:
        raise EntryDefect(
            f"the session entry would hold block marker(s) {', '.join(sorted(set(markers)))} — in "
            f"its title, summary or a slot. An entry is a file of its own, so a marker there is a "
            f"second copy of that key for every tool that reads markers. Name the block in words.")
    return target.sessions / f"{stem}.md", entry, text


def _to_the_second(moment: datetime.datetime) -> datetime.datetime:
    """``moment`` with its UTC offset and no fraction of a second — a clock without an offset is
    taken as this machine's local time."""
    return moment.astimezone().replace(microsecond=0) if moment.utcoffset() is None \
        else moment.replace(microsecond=0)


# ---- stage: everything knowable before the run is promoted ---------------------------------------

def check(target: Target, payload: HandoffPayload, *,
          clock: Callable[[], datetime.datetime] = now) -> List[RegionEdit]:
    """Locate, check bases and task ids, apply and verify the region edits in memory, and build the
    entry with the number it WOULD get now. Writes nothing. Raises what ``run`` would report."""
    _, edits = _regions(target, payload)
    _, _, text = build_entry(target, payload, next_number(target), clock)
    return [*edits, RegionEdit("log-entry", "create", "", text)]


def _regions(target: Target, payload: HandoffPayload) -> Tuple[Dict[str, str], List[RegionEdit]]:
    """The region edits, in memory: ``(modified text by file, edits)``. The stale-base refusal names
    the command to fetch the region again — which, for an arc, needs the arc as well."""
    try:
        grouped, texts = _collect(target, payload)
    except StaleBaseError as exc:
        if target.arc is None:
            raise
        raise StaleBaseError(f"{exc} The fetch needs the arc too: add `--arc {target.arc}`.") from exc
    return _apply_and_verify(grouped, texts)


# ---- the region edits, collected beside schema 1's `_collect_edits` -----------------------------

#: One file's edits: ``(role, region, content)`` each.
Grouped = Dict[str, List[Tuple[str, Region, str]]]


class _Texts:
    """The tracking files this handoff reads, each read once: the edits are located in, applied to
    and verified against the SAME text."""

    def __init__(self, base: Path) -> None:
        self.base, self.read = base, {}

    def __call__(self, rel: str) -> str:
        if rel not in self.read:
            self.read[rel] = fileio.read_text(self.base / rel)
        return self.read[rel]


def _collect(target: Target, payload: HandoffPayload) -> Tuple[Grouped, _Texts]:
    """Every region edit, grouped by the file it lands in — a checkoff under the file the search
    found it in — with the texts they were located in. Refuses a task the task files cannot take."""
    texts = _Texts(target.base)
    blocks = _block_edits(target, payload, texts)
    filed = _filed(target, payload)
    book = tasks.existing_task_files(target.base, target.loaded) if filed or payload.checkoffs else []
    tasks.refuse_ids_taken(filed, book, texts)
    checkoffs = _checkoff_edits(payload, filed, book, texts)
    return _grouped([*blocks, *checkoffs]), texts


def _filed(target: Target, payload: HandoffPayload) -> List[tasks.FiledTask]:
    """The tasks the payload's blocks file, their ids checked (``tasks.filed_tasks``)."""
    return tasks.filed_tasks(target.register, payload.blocks, filing_key(target), target.arc)


def filing_key(target: Target) -> str:
    """The key this handoff files tasks under: its arc's, else the register's ``task_key``."""
    return target.meta.key if target.meta else target.register.task_key


def _block_edits(target: Target, payload: HandoffPayload, texts: _Texts) -> list:
    """``(file, role, region, content)`` for each payload block. A task file is checked to be there
    BEFORE it is read: an arc may have none (AB-D21 (5))."""
    edits = []
    for role, content in payload.blocks.items():
        spec = target.register[role]
        if is_task_append(target.register, role):
            tasks.require_task_file(target.base, spec["file"], role,
                                    arc=target.arc if spec["scope"] == "arc" else None)
        region = _enrich(locate(spec, texts(spec["file"])), role, spec, _target_of(spec))
        _require_fresh_base(role, spec["file"], region, payload.bases.get(role))
        _refuse_a_marker_gained(role, spec["file"], region, content, payload.raw)
        edits.append((spec["file"], role, region, _normalize_block(content)))
    return edits


def _refuse_a_marker_gained(role: str, rel: str, region: Region, content: str, raw: str) -> None:
    """T-227 (c): the block markers ``content`` holds beyond those of the text it replaces (an append replaces
    nothing) are the author's — refused naming the role and every line of its block that holds one, numbered as the
    payload file's lines (C9; ``line_in_payload``): of two copies nothing here tells which the author typed (4.2-10,
    b7). A marker the region already held, as a nested block, is not new."""
    kept = Counter(block_markers(region.interior)) if region.mode == "replace" else Counter()
    gained = Counter(block_markers(content)) - kept
    if not gained:
        return
    lines = [(line_in_payload(raw, role, at), text) for at, text in enumerate(content.split("\n"), start=1)
             if any(marker in text for marker in gained)]
    raise MarkerInNewText(
        f"role '{role}' in {rel}: {_lines_that_hold(lines)} the block marker(s) {', '.join(sorted(gained))} — a marker "
        f"the file does not hold there is a second copy of that key for every tool that reads markers. Name the block "
        f"in words, then stage again.")


def _lines_that_hold(lines: List[Tuple[int, str]]) -> str:
    """The payload's ``(number, text)`` lines as the subject of a sentence: one by its number and its text, several
    by their numbers."""
    if len(lines) == 1:
        return f"line {lines[0][0]} of the payload, {lines[0][1].strip()!r}, holds"
    return f"lines {', '.join(str(number) for number, _ in lines[:-1])} and {lines[-1][0]} of the payload hold"


def line_in_payload(raw: str, role: str, number: int) -> int:
    """The payload file's line of line ``number`` of ``role``'s block: the block's lines are those after its header,
    as the parser splits them (``splitlines``) — the header found as the parser reads one — and the file's are counted
    as an editor counts them, at LF only: a form feed or a U+2028 above ends no line there (4.2-10, b7)."""
    header = re.compile(rf"^## role: {re.escape(role)}(?: base: \S+)?\s*$")
    pieces = raw.splitlines(keepends=True)
    at = next(at for at, text in enumerate(pieces) if header.match(text)) + number
    return "".join(pieces[:at]).count("\n") + 1


def _checkoff_edits(payload: HandoffPayload, filed, book, texts: _Texts) -> list:
    """``(file, role, region, "")`` for each checkoff, in whichever task file holds its id."""
    edits = []
    for task_id in payload.checkoffs:
        task = tasks.holder_of(task_id, book, texts, filed)
        region = _enrich(locate(task.spec, texts(task.file), task_id=task_id), task.role, task.spec, task_id)
        edits.append((task.file, task.role, region, ""))
    return edits


def _grouped(edits: list) -> Grouped:
    grouped: Grouped = {}
    for rel, role, region, content in edits:
        grouped.setdefault(rel, []).append((role, region, content))
    return grouped


def _apply_and_verify(grouped: Grouped, texts: _Texts) -> Tuple[Dict[str, str], List[RegionEdit]]:
    """Each file's edits applied and verified TOGETHER — one pass per file, so an append and a
    checkoff in one task file are checked against each other (``verify``'s overlap guard)."""
    modified_by_file: Dict[str, str] = {}
    region_edits: List[RegionEdit] = []
    for rel, items in grouped.items():
        original = texts(rel)
        modified_by_file[rel] = _apply_all(original, items)
        orchestrator.verify(original, modified_by_file[rel], [(region, content) for _, region, content in items])
        region_edits.extend(RegionEdit(role, region.mode, region.interior, content) for role, region, content in items)
    return modified_by_file, region_edits


# ---- promote: the transaction --------------------------------------------------------------------

def run(target: Target, payload: HandoffPayload, *, git, run_dir: Path, handle: str,
        clock: Callable[[], datetime.datetime] = now, project_git=None) -> RunReport:
    """Mint the number, write the region edits, the entry and ``LATEST`` or ``arc.yaml``, and commit
    them with the run's handle as a trailer — or leave the store exactly at HEAD.

    ``git`` is the STORE's adapter: the precondition, ``add``, ``commit``, the rollback.
    ``project_git`` is the PROJECT's, whose HEAD an arc records as ``last_handoff_head`` (AB-D19 (5)
    — right under an external root, where the handoff makes no project commit); ``None`` means the
    same repository as ``git`` (an in-repo root)."""
    refusal = _refusal_to_start(git, target, payload)
    if refusal:
        return _fail(run_dir, refusal, verify_ok=False, edits=[], rolled_back=False)

    try:
        number = next_number(target)
        modified_by_file, edits = _regions(target, payload)
        entry_path, entry, text = build_entry(target, payload, number, clock)
    except tuple(_LABELS) as exc:
        return _fail(run_dir, _refused(exc), verify_ok=False, edits=[])
    edits = [*edits, RegionEdit("log-entry", "create", "", text)]
    # What was written — no more: a file the precondition guarded and nothing changed stays out.
    region_paths = _absolute(target.base, sorted(modified_by_file))

    head = (git if project_git is None else project_git).head()
    latest_existed = target.latest is not None and target.latest.exists()
    bookkeeping = target.latest if target.latest is not None else target.arc_file
    commit_paths = [*region_paths, entry_path, bookkeeping]
    # What git already knows — all a restore may name before `add`: an untracked path in the
    # pathspec makes git abort the WHOLE restore.
    known = [*region_paths] + ([bookkeeping] if target.arc_file or latest_existed else [])
    created: List[Path] = []
    staged = False
    try:
        _write_all(target.base, modified_by_file)
        target.sessions.mkdir(parents=True, exist_ok=True)
        fileio.create_text(entry_path, text)
        created.append(entry_path)
        if target.latest is not None:
            if not latest_existed:
                created.append(target.latest)
            _write_latest(target.latest, entry_path.stem)
        else:
            _write_meta(target.arc_file, replace(
                target.meta, last_handoff_head=head, phase=payload.phase or target.meta.phase))
        git.add(commit_paths)
        staged = True
        git.commit(_commit_message(entry.handle, entry.title, handle))
    except Exception as exc:
        undo_failure = _roll_back(git, commit_paths if staged else known, created)
        return _apply_failed(run_dir, exc, undo_failure, edits=edits, entry=entry.handle)

    report = RunReport(number, True, False, "", True, edits, entry=entry.handle)
    write_report(run_dir, report)
    return report


# ---- an amend: the regions only (step 1.7; AB-D21 (6)) --------------------------------------------

def newest_entry(target: Target) -> str:
    """The handle of the newest entry — what an amend's commit is titled by: an arc's highest entry,
    or outside an arc the one ``LATEST`` names. It is the number before the one the next handoff
    would mint, so ``LATEST`` is trusted exactly as far as ``next_number`` trusts it. Raises
    ``NothingToAmend`` when there is no entry yet."""
    number = next_number(target) - 1
    if number < 1:
        raise NothingToAmend(_nothing_to_amend(target))
    return handle_for(target.meta.key if target.meta else None, number)


def _nothing_to_amend(target: Target) -> str:
    where = (f"arc '{target.arc}' has no session entry yet ({target.sessions})" if target.arc
             else f"there is no session outside any arc yet ({target.latest} names none)")
    return (f"{where} — an amend adds to the newest entry's handoff and its commit is titled by that "
            f"entry's handle, so there is nothing to amend. Hand off without --amend: that handoff "
            f"writes the first entry.")


def check_amend(target: Target, payload: HandoffPayload) -> Tuple[str, List[RegionEdit]]:
    """An amend's stage: ``(the entry it would be titled by now, its region edits)``, located,
    checked, applied and verified in memory. Writes nothing. Raises what ``amend`` would report."""
    newest = newest_entry(target)
    _, edits = _regions(target, payload)
    return newest, edits


def amend(target: Target, payload: HandoffPayload, *, git, run_dir: Path, handle: str) -> RunReport:
    """Write an amend's region edits and commit them, titled by the newest entry's handle and with
    the run's handle as a trailer — or leave the store exactly at HEAD. No entry, no number, no
    ``LATEST``; ``arc.yaml`` is not written, so the arc's harvest boundary does not move — and an amend
    reads no HEAD, so ``git``, the STORE's adapter, is all it asks."""
    refusal = _refusal_to_start(git, target, payload)
    if refusal:
        return _fail(run_dir, refusal, verify_ok=False, edits=[], rolled_back=False)

    try:
        newest = newest_entry(target)
        modified_by_file, edits = _regions(target, payload)
    except tuple(_LABELS) as exc:
        return _fail(run_dir, _refused(exc), verify_ok=False, edits=[])
    # Each one a file the precondition proved clean, so git knows it: a restore may name them all.
    written = _absolute(target.base, sorted(modified_by_file))

    try:
        _write_all(target.base, modified_by_file)
        git.add(written)
        git.commit(_commit_message(newest, AMEND_TITLE, handle))
    except Exception as exc:
        return _apply_failed(run_dir, exc, _roll_back(git, written, []), edits=edits, entry=newest)

    report = RunReport(0, True, False, "", True, edits, entry=newest)
    write_report(run_dir, report)
    return report


# ---- what both transactions share -----------------------------------------------------------------

def _refusal_to_start(git, target: Target, payload: HandoffPayload) -> str:
    """Why the transaction may not start — the clean-tree precondition, or task files that cannot
    even be listed — or "" when it may."""
    try:
        return _precondition(git, _guarded(target, payload))
    except tasks.TaskFilesRefusal as exc:
        return _refused(exc)


def _refused(exc: BaseException) -> str:
    """A refusal as a failed run's reason: ``[kind] label: message`` — the CLI maps the kind."""
    return f"[{getattr(exc, 'kind', 'payload')}] {_LABELS[type(exc)]}: {exc}"


def _commit_message(entry: str, title: str, handle: str) -> str:
    return f"{SUBJECT_PREFIX}{entry} — {title}\n\n{TRAILER}: {handle}\n"


def _apply_failed(run_dir: Path, exc: Exception, undo_failure: str, *, edits: List[RegionEdit],
                  entry: str) -> RunReport:
    """The report of a transaction that failed after it began writing; ``undo_failure`` is
    ``_roll_back``'s answer."""
    if undo_failure:
        return _fail(run_dir, f"apply/commit failed: {exc}; ROLLBACK FAILED: {undo_failure} — "
                              f"the tracking files may still hold this handoff's edits",
                     verify_ok=True, edits=edits, rolled_back=False, entry=entry)
    return _fail(run_dir, f"apply/commit failed: {exc}", verify_ok=True, edits=edits, entry=entry)


def _guarded(target: Target, payload: HandoffPayload) -> List[Path]:
    """What the clean-tree precondition covers, fixed BEFORE anything is located: the block files,
    the sessions folder — every file there this transaction then finds new is its own to remove, and
    an untracked leftover would shift the number (AB-D12) — and the arc's ``arc.yaml``. When the
    payload files or checks off a task, EVERY task file: a checkoff's file is known only after the
    search, and the search and the uniqueness check read them all."""
    files = {target.register[role]["file"] for role in payload.blocks}
    if _works_tasks(target, payload):
        files |= {task.file for task in tasks.existing_task_files(target.base, target.loaded)}
    guarded = [*_absolute(target.base, sorted(files)), target.sessions]
    return guarded + ([target.arc_file] if target.arc_file else [])


def _works_tasks(target: Target, payload: HandoffPayload) -> bool:
    """Whether the payload files a task or checks one off."""
    return bool(payload.checkoffs) or any(is_task_append(target.register, role) for role in payload.blocks)


_LABELS = {LocatorError: "locate failed", StaleBaseError: "stale base", VerifyError: "verify failed",
           EntryDefect: "entry refused", MarkerInNewText: "block marker", TrackingRefusal: "no number to mint",
           NothingToAmend: "nothing to amend",
           tasks.TaskRefusal: "task refused", tasks.TaskFilesRefusal: "task files"}


def _write_latest(path: Path, stem: str) -> None:
    fileio.write_text(path, f"{stem}\n")


def _write_meta(path: Path, meta: ArcMeta) -> None:
    write_arc(path, meta)


def _roll_back(git, known_to_git: List[Path], created: List[Path]) -> str:
    """Return the store to HEAD: "" when done, else why it could not be.

    ``known_to_git`` are restored from HEAD — which also removes a new file once it is STAGED.
    ``created`` are the files this transaction made; any still there (it failed before ``add``, when
    git had not seen them) are removed. The precondition proved the sessions folder clean, so they
    are this transaction's own.
    """
    try:
        if known_to_git:
            git.restore_head(known_to_git)
        for path in created:
            path.unlink(missing_ok=True)
    except Exception as exc:
        return str(exc) or type(exc).__name__
    return ""


def _fail(run_dir: Path, reason: str, *, verify_ok: bool, edits: List[RegionEdit],
          rolled_back: bool = True, entry: Optional[str] = None) -> RunReport:
    report = RunReport(0, False, rolled_back, reason, verify_ok, edits, entry=entry or NOT_MINTED)
    write_report(run_dir, report)
    return report


# ---- a promote repeated ---------------------------------------------------------------------------

def committed_entry(git, handle: str) -> Optional[str]:
    """The entry handle (``P3#3``, ``s144``) the run ``handle`` was committed as, or ``None`` when no
    commit reachable from HEAD carries it — ``git`` is the STORE's adapter, where the commit is. Asked BEFORE the guards and the minting: a promote that
    already committed must say so, wherever the checkout has moved since."""
    subject = git.subject_of_run(TRAILER, handle)
    if subject is None:
        return None
    return subject[len(SUBJECT_PREFIX):].split(" — ", 1)[0] if subject.startswith(SUBJECT_PREFIX) else subject


def status_of(exc: BaseException) -> str:
    """The JSON ``status`` a refusal is reported under. Never ``internal_tool_bug`` for something the
    author or the checkout caused — that status asks for a bug report."""
    if isinstance(exc, Refused):
        return exc.status
    if isinstance(exc, BranchError):
        return "branch_error"
    if isinstance(exc, ArcRefusal):
        return "arc_error"
    if isinstance(exc, (TrackingRefusal, tasks.TaskFilesRefusal)):
        return "tracking_error"
    return "payload_error" if getattr(exc, "kind", "internal") == "payload" else "internal_tool_bug"
