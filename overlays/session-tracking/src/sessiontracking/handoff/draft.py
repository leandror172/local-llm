"""`st-handoff --draft [--arc NAME] [--amend]` — the engine writes the handoff's draft; the author edits it and stages
it (session-arcs step 4.2; AB-D36 (1), AB-D37). Register schema 2 only: a schema-1 repository's handoff is written by
hand until it migrates (AB-D37 (1)).

**What it asks first — everything, before its one write.** ``<root>/local`` is a folder or absent; no run is pending
(promote or abort it first); what lies at the draft's path is a draft ``--draft`` wrote and nobody edited (else stage
it or move it away); where the handoff may run (``schema2.resolve``); every tracking file it reads is UTF-8; every
region it copies survives its own round trip through the payload parser, judged by the stage's own rule
(``schema2.left_out``); and then the STAGE'S OWN in-memory check — ``schema2.admitted`` and ``schema2.checked`` —
over the draft's text with the author's slots given placeholder values, never a second list of refusals. Uncommitted
tracking files WARN (AB-D37 (3)): the stage refuses over the files its payload writes. Two roles whose regions
overlap WARN too: edit at most one of them in a handoff (4.2-5, mend 5; 4.2-10). A refusal over a tracking file to
mend and commit names it by its full path.

**What it writes — one file**, ``<root>/local/handoff-draft[-<arc>].md`` (``Roots.local``): the frontmatter the
register takes; head lines, which both parsers keep nothing of — the stamp, that staging consumes the file, which
commits seeded ``what_was_done``; the entry's slots; every replace region verbatim with its base — the arc's first;
LAST the task block, empty: the arc's on an arc, the shared one outside any (left out, with a warning, when its file
does not hold it). A region left as it was, and an empty task block, are left out at the stage. With ``--amend``: the
frontmatter, the head lines and the task block — or, where that block is not there, the frontmatter's ``checkoffs:``
alone, while an open task has an id a checkoff can use (4.2-10, mend 5).

**The stamp** names the engine, the draft's KIND (a handoff's or an amend's), the project's HEAD, a hash of the
register file and a hash of the whole draft but the stamp line itself — so a second ``--draft`` replaces an untouched
draft and refuses one with any edit, the head lines' included; the stage refuses a draft staged as the other kind, and
says what moved since (``stamp_of``, ``fingerprint``) — the commits by the rule that would make the seed now
(``harvest.seed_for``), or, where the drafted HEAD is no ancestor of this one, that the history no longer holds it
(``drafted_before``).

**Every command a sentence here prints** carries ``--arc``, ``--amend`` and the location flags the run was given
(``Where``: ``--repo-root``, ``--registry``), so it runs as printed (``command_flags``).
"""

from __future__ import annotations

import hashlib
import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

import sessiontracking
from sessiontracking import fileio
from sessiontracking.console import on_one_line
from sessiontracking.handoff import harvest, schema2, tasks
from sessiontracking.handoff.guards import BranchError
from sessiontracking.handoff.payload import PayloadError, parse
from sessiontracking.handoff.runlog import pending_handles
from sessiontracking.handoff.verifier import block_markers
from sessiontracking.register import LocatorError, Register, is_task_append, locate, region_base
from sessiontracking.roots import Roots

#: The draft's file name in ``Roots.local`` — with ``-<arc>`` before the ``.md`` for an arc.
DRAFT_STEM = "handoff-draft"
#: The two kinds of draft the stamp records: a handoff's (a new entry) and an amend's.
FULL, AMEND = "full", "amend"
#: The stamp line, the first head line.
STAMP = re.compile(r"^st-handoff --draft: engine (\S+), (full|amend) draft, project HEAD (\S+), "
                   r"register ([0-9a-f]{16}), body ([0-9a-f]{16})$")
CONSUMED = "Staging consumes this file; its text is then kept in the run's input.md."
#: What the author's slots hold while the draft is checked by the stage — never written.
PLACEHOLDER = "checked by st-handoff --draft"
ENTRY_SLOTS = ("summary", "context", "what_was_done", "decisions", "next", "gotchas")
ROLE_LINE = re.compile(r"^## role: (\S+)")


@dataclass(frozen=True)
class Where:
    """The location flags a run was given — ``--repo-root`` (the work tree's top), ``--registry`` (absolute) — which a
    command its sentences print must carry to run as printed from anywhere; ``None``: not given."""

    repo_root: Optional[Path] = None
    registry: Optional[Path] = None

    def flags(self) -> str:
        given = (("--repo-root", self.repo_root), ("--registry", self.registry))
        return "".join(f' {flag} "{path}"' for flag, path in given if path is not None)


@dataclass(frozen=True)
class Request:
    """One ``st-handoff --draft``: the roots, the register and the file it was read from, the arc's folder name (or
    ``None``), whether it is an amend's draft, the two git adapters (``cli.Repositories``), the location flags given."""

    roots: Roots
    register: Register
    registry: Path
    arc: Optional[str]
    amend: bool
    repos: object
    where: Where = field(default_factory=Where)


@dataclass(frozen=True)
class Copied:
    """A replace region as the draft copies it: its role, file, span, base, interior, and the line of the file its
    interior starts on (counted from 1)."""

    role: str
    file: str
    start: int
    end: int
    base: str
    interior: str
    line: int = 1


@dataclass(frozen=True)
class Stamp:
    engine: str
    kind: str
    head: str
    register: str
    body: str


@dataclass(frozen=True)
class Draft:
    """What the draft holds, before it is rendered."""

    title: str
    slots: Tuple[Tuple[str, str], ...]
    regions: Tuple[Copied, ...]
    task_role: Optional[str]
    task_text: str
    checkoffs: str = "[]"


@dataclass(frozen=True)
class Made:
    """The draft as made from the tracking files, before its text: what it holds, the task ids its JSON names, the
    seed, and the warnings its making gave."""

    draft: Draft
    ids: "TaskIds"
    seed: Optional[harvest.Seed]
    warnings: Tuple[str, ...]


# ---- the command --------------------------------------------------------------------------------------------------

def write_draft(request: Request) -> dict:
    """Ask everything (module doc), then write the draft and return the JSON answer. Raises ``schema2.Refused``."""
    path = draft_path(request.roots, request.arc)
    _refuse_a_local_that_is_no_folder(request.roots.local)
    _refuse_a_pending_run(request.roots, request.where)
    replacing = _refuse_an_edited_draft(path, request.arc, request.where)
    target = _resolved(request)
    made = _made(request, target)
    _refuse_an_amend_with_nothing_to_offer(request, target, made)
    found = _stage_check(request, rendered(_with_placeholders(made, request.amend), request.amend))
    text = stamped(request, rendered(made.draft, request.amend), made.seed)
    warnings = [*made.warnings, *found.warnings, *_uncommitted_warnings(request, target), *_replaced(path, replacing)]
    return _answer(_write(path, text), text, target, made, warnings)


def _made(request: Request, target: schema2.Target) -> Made:
    """The draft's content and its warnings: the regions (none for an amend), each surviving its round trip; the
    task block; the task ids; the seed."""
    regions, missing = ([], []) if request.amend else copied_regions(target)
    _refuse_a_region_that_does_not_round_trip(regions, request.register, target.base)
    task, no_block = task_block(target)
    seed = _seed(request)
    draft = _the_draft(target, regions, seed, task)
    said = (*missing, *two_roles_on_one_span(regions, request.registry), *no_block, *subjects_left_out(seed))
    return Made(draft, _task_ids(target), seed, said)


def draft_path(roots: Roots, arc: Optional[str]) -> Path:
    """``<root>/local/handoff-draft.md``, or ``handoff-draft-<arc>.md`` for an arc."""
    return roots.local / (f"{DRAFT_STEM}-{arc}.md" if arc else f"{DRAFT_STEM}.md")


def _refuse_an_amend_with_nothing_to_offer(request: Request, target: schema2.Target, made: Made) -> None:
    """An amend files tasks or checks them off: a draft of one with no task block (``task_block``) AND no open task a
    checkoff could name would offer the author nothing — refused, saying both (4.2-10, mend 5)."""
    if not request.amend or made.draft.task_role or made.ids.open_ids:
        return
    role = task_role(target)
    block = "the register names no block to file a task in" if role is None else (
        f"the task block of role '{role}' is not in {target.base / target.register[role]['file']}")
    raise schema2.Refused("tracking_error", (
        f"an amend files tasks or checks them off, and neither can be done here: {block}, and no open task has an id a "
        f"checkoff can use. Mend one of the two and commit it, then draft again; or hand off without --amend. Nothing "
        f"was written."), 1)


def _write(path: Path, text: str) -> Path:
    """The one write: ``text`` at ``path``, its folder (``Roots.local``) made when missing. Returns ``path``; a write
    that fails is refused in one sentence (``Refused``), naming the file."""
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        fileio.write_text(path, text)
    except OSError as error:
        raise schema2.Refused("error", f"the draft could not be written to {path}: {error.strerror or error}. "
                                       f"Nothing was written.", 1) from error
    return path


def _stage_check(request: Request, text: str) -> schema2.Admitted:
    """The STAGE'S OWN check over ``text`` — parse, validate, admit, check — writing nothing. Raises ``Refused`` with
    the status and exit code the stage gives for the same cause."""
    found = schema2.admitted(text, request.roots, request.register, request.arc, amend=request.amend,
                             git=request.repos.project)
    try:
        schema2.checked(found, amend=request.amend)
    except Exception as exc:  # the stage's own catch: every refusal of the in-memory check, mapped by its kind
        raise schema2.Refused(schema2.status_of(exc), str(exc), 1) from exc
    return found


def _uncommitted_warnings(request: Request, target: schema2.Target) -> List[str]:
    """One warning naming every uncommitted path a handoff here could write (AB-D37 (3)) — as git names it in the
    repository that holds it, which it names (``schema2.Uncommitted``) — none when all are clean."""
    try:
        dirty = schema2.uncommitted(request.repos.store, schema2.writable_paths(target))
    except (schema2.StoreError, tasks.TaskFilesRefusal) as exc:
        return [f"whether the tracking files are committed could not be asked: {exc}"]
    if not dirty.paths:
        return []
    return [f"uncommitted changes {dirty.said()} — the stage refuses while a file its payload writes holds one: "
            f"commit them there (or restore them) before staging"]


def _replaced(path: Path, replacing: bool) -> List[str]:
    return [f"{path} held a draft left as `st-handoff --draft` wrote it; it was replaced"] if replacing else []


def _answer(path: Path, text: str, target: schema2.Target, made: Made, warnings: List[str]) -> dict:
    """The JSON: ``next_task_ids`` names a key only when the draft carries a task block to file under it."""
    seed, ids = made.seed, made.ids
    answer = {"status": "draft_written", "path": str(path), "bytes": len(text.encode("utf-8")),
              "sections": sections(text), "next_task_ids": {ids.key: ids.next_id} if made.draft.task_role else {},
              "open_task_ids": ids.open_ids,
              "seed": None if seed is None else {"boundary": seed.boundary, "count": len(seeded_subjects(seed)),
                                                 "notes": list(seed.notes)},
              "warnings": warnings}
    return {**answer, "phase": target.meta.phase} if target.meta else answer


def sections(text: str) -> Dict[str, List[int]]:
    """Each ``## role:`` section of ``text`` → ``[its first line, its last line]``, counted from 1."""
    lines = text.split("\n")[:-1] if text.endswith("\n") else text.split("\n")
    starts = [(at, ROLE_LINE.match(line).group(1)) for at, line in enumerate(lines, start=1) if ROLE_LINE.match(line)]
    ends = [at - 1 for at, _ in starts[1:]] + [len(lines)]
    return {role: [start, end] for (start, role), end in zip(starts, ends)}


# ---- what refuses a draft before anything is read ------------------------------------------------------------------

def _refuse_a_local_that_is_no_folder(local: Path) -> None:
    if local.exists() and not local.is_dir():
        raise schema2.Refused("error", (
            f"{local} is a file, where the drafts and the run folders go — move it away; then draft again. Nothing "
            f"was written."), 1)


def _refuse_a_pending_run(roots: Roots, where: Where) -> None:
    """A run staged and not promoted: a draft made now would be staged beside it (AB-D37 (4)) — refused, naming it."""
    handles = pending_handles(roots)
    if handles:
        first, flags = handles[0], command_flags(None, False, where)
        raise schema2.Refused("error", (
            f"a staged run is waiting: {', '.join(handles)} — a draft made now would be staged beside it, and if both "
            f"write one region, the one promoted second is refused for it. Promote {first} with "
            f"`st-handoff --id {first}{flags}`, or abandon it with `st-handoff --abort {first}{flags}`; then draft "
            f"again."), 1)


def _refuse_an_edited_draft(path: Path, arc: Optional[str], where: Where) -> bool:
    """Whether an UNTOUCHED draft lies at ``path`` (it is replaced); refuses anything else there — a draft with any
    edit, or what no ``--draft`` wrote (C13: no stage of it is offered)."""
    text = _what_lies_at(path)
    if text is None:
        return False
    stamp = stamp_of(text)
    if stamp is None:
        raise schema2.Refused("error", _not_a_draft(path, "it holds no stamp of `st-handoff --draft`"), 1)
    if stamp.body == fingerprint(text):
        return True
    raise schema2.Refused("error", (
        f"{path} holds edits since `st-handoff --draft` wrote it — a new draft would overwrite them. Stage it "
        f"(`st-handoff --payload \"{path}\"{command_flags(arc, is_an_amend(text), where)}`), or move it away; "
        f"then draft again. Nothing was written."), 1)


def the_way_to_a_payload(roots: Roots, arc: Optional[str], amend: bool, where: Where) -> str:
    """What a stage says when its payload is not there and no run waits (T-217; 4.2-10, mend 4): the `--draft` that
    writes a new one — or, where what lies at the draft's path would refuse it, that refusal's own sentence, which
    names the file and, for an edited draft, the command that stages it."""
    try:
        _refuse_a_local_that_is_no_folder(roots.local)
        _refuse_an_edited_draft(draft_path(roots, arc), arc, where)
    except schema2.Refused as refused:
        return refused.reason
    return f"`st-handoff --draft{command_flags(arc, amend, where)}` writes a new draft."


def _what_lies_at(path: Path) -> Optional[str]:
    """The text at the draft's path, ``None`` when nothing is there; refuses a folder and a file that is not UTF-8."""
    if path.is_dir():
        raise schema2.Refused("error", _not_a_draft(path, "it is a folder"), 1)
    if not path.exists():
        return None
    try:
        return fileio.read_text(path)
    except UnicodeDecodeError as exc:
        raise schema2.Refused("error", _not_a_draft(path, "it is not UTF-8 text"), 1) from exc


def _not_a_draft(path: Path, why: str) -> str:
    return (f"{path} is not a draft `st-handoff --draft` wrote — {why}. Move it away; then draft again. Nothing was "
            f"written.")


def command_flags(arc: Optional[str], amend: bool, where: Where = Where()) -> str:
    """What a printed `st-handoff` command adds so it runs as printed: ` --arc <arc>`, ` --amend`, then the location
    flags the run was given (``Where.flags``)."""
    return (f" --arc {arc}" if arc else "") + (" --amend" if amend else "") + where.flags()


def is_an_amend(text: str) -> bool:
    """Whether a payload's text is an amend's — it holds no entry section (every handoff's holds one)."""
    return not any(ROLE_LINE.match(line) and ROLE_LINE.match(line).group(1) == "log-entry"
                   for line in text.splitlines())


def _resolved(request: Request) -> schema2.Target:
    try:
        return schema2.resolve(request.roots, request.register, request.arc,
                               request.repos.project.current_branch(), git=request.repos.project)
    except (BranchError, schema2.ArcRefusal) as exc:
        raise schema2.Refused(schema2.status_of(exc), str(exc), 1) from exc


# ---- the regions ---------------------------------------------------------------------------------------------------

class _NotThere(Exception):
    """A role's region its file lacks: the role is left out of the draft and named in ``warnings``."""


def tracking_text(base: Path, rel: str) -> str:
    """The tracking file ``rel``'s text — refused, naming the file, when it is not UTF-8 (A8): a draft reads every
    file it copies a region from or counts task ids in, so one stray byte would stop it with no sentence."""
    try:
        return fileio.read_text(base / rel)
    except UnicodeDecodeError as exc:
        raise schema2.Refused("tracking_error", (
            f"{base / rel} is not UTF-8 text (byte {exc.start}: {exc.reason}) — a draft reads it whole. Save it as "
            f"UTF-8 and commit it; then draft again. Nothing was written."), 1) from exc


def replace_roles(target: schema2.Target) -> List[Tuple[str, dict]]:
    """The replace roles a handoff of ``target`` writes — on an arc, the arc's first, then the shared ones."""
    roles = [(name, spec) for name, spec in target.register.items()
             if spec.get("write_mode") == "replace" and (target.arc is not None or spec.get("scope") != "arc")]
    return sorted(roles, key=lambda item: item[1].get("scope") != "arc")


def copied_regions(target: schema2.Target) -> Tuple[List[Copied], List[str]]:
    """``(every replace region located, the warning for each role whose region its file lacks)``."""
    copied, missing = [], []
    for role, spec in replace_roles(target):
        try:
            copied.append(_copy(target.base, role, spec))
        except _NotThere as exc:
            missing.append(f"role '{role}' is left out of the draft: {exc}")
    return copied, missing


def _copy(base: Path, role: str, spec: dict) -> Copied:
    text, region = _located(base, spec)
    return Copied(role, spec["file"], region.start, region.end, region_base(region), region.interior,
                  text.count("\n", 0, region.start) + 1)


def _located(base: Path, spec: dict):
    """``(the file's text, the role's region in it)``; raises ``_NotThere`` when the file or the region is not
    there, ``Refused`` when the file is not UTF-8 (``tracking_text``)."""
    if not (base / spec["file"]).is_file():
        raise _NotThere(f"its file {spec['file']} is not there")
    text = tracking_text(base, spec["file"])
    try:
        return text, locate(spec, text)
    except LocatorError as exc:
        raise _NotThere(str(exc)) from exc


def two_roles_on_one_span(regions: Sequence[Copied], registry: Path) -> List[str]:
    """A warning for each pair of roles whose regions overlap — equal, nested or partly (A6): the register's to mend,
    and no handoff's to refuse, since one that edits at most one of the two commits. What the stage does with both
    edited is not said: it depends on the shape (4.2-10, a9)."""
    return [f"roles '{first.role}' and '{second.role}' of the register ({registry}) locate overlapping spans of "
            f"{first.file}: edit at most one of them in a handoff, and give each role a block of its own in the "
            f"register"
            for at, first in enumerate(regions) for second in regions[at + 1:]
            if first.file == second.file and _overlap(first, second)]


def _overlap(first: Copied, second: Copied) -> bool:
    return (first.start, first.end) == (second.start, second.end) or (
        first.start < second.end and second.start < first.end)


def _refuse_a_region_that_does_not_round_trip(regions: Sequence[Copied], register: Register, base: Path) -> None:
    for region in regions:
        failure = round_trip_failure(region, register, base)
        if failure:
            raise schema2.Refused("tracking_error", failure, 1)


def round_trip_failure(region: Copied, register: Register, base: Path) -> str:
    """Why ``region``, copied into a payload as the draft copies it, would not be LEFT AS IT WAS by the stage's own
    parser and rule (``schema2.left_out``) — or "" when it would. One invariant, whatever the line's shape. ``base``
    is the tracking root, which the file to mend is named from."""
    text = f"---\n---\n## role: {region.role} base: {region.base}\n{region.interior}\n## role: log-entry\n"
    try:
        payload = parse(text, schema=2)
    except PayloadError as exc:
        return _not_round_tripped(region, base, _why_the_parser_refuses(region, exc))
    if region.role in schema2.left_out(payload, register):
        return ""
    number, line = first_changed_line(region.interior, payload.blocks.get(region.role, ""))
    return _not_round_tripped(region, base, (
        f"line {region.line + number - 1} of {region.file}, {line!r}, would come back changed. Staged, the region "
        f"would be written changed"))


def _not_round_tripped(region: Copied, base: Path, why: str) -> str:
    return (f"role '{region.role}' in {region.file} cannot be copied into a draft as it stands: {why}. Mend that line "
            f"in {base / region.file} and commit it; then draft again.")


def _why_the_parser_refuses(region: Copied, refusal: PayloadError) -> str:
    """What the payload parser makes of ``region``: a line it reads as a role header (b4, c1) — named as the tracking
    file's line, with the parser's own reason. A region with no such line is refused for its role's own header: the
    reason alone."""
    found = next(((number, line) for number, line in enumerate(region.interior.split("\n"), start=1)
                  if any(ROLE_LINE.match(piece) for piece in line.splitlines())), None)
    if found is None:
        return f"the payload parser refuses it: {refusal}"
    number, line = found
    return (f"line {region.line + number - 1} of {region.file}, {line!r}, would be read as a role header by the "
            f"payload parser, which refuses the payload ({refusal})")


def first_changed_line(before: str, after: str) -> Tuple[int, str]:
    """``(number, text)`` of the first line of ``before`` that ``after`` does not hold at the same place — lines split
    at LF only; when every line matches, the last line of ``before``."""
    old, new = before.split("\n"), after.split("\n")
    for number, line in enumerate(old, start=1):
        if number > len(new) or new[number - 1] != line:
            return number, line
    return len(old), old[-1]


# ---- the tasks and the seed ----------------------------------------------------------------------------------------

def _reader(base: Path):
    return lambda rel: tracking_text(base, rel)


@dataclass(frozen=True)
class TaskIds:
    """The key this handoff files under, the next id it takes, and the open ids a checkoff can use."""

    key: str
    next_id: str
    open_ids: List[str]


def _task_ids(target: schema2.Target) -> TaskIds:
    """The ids the draft's JSON names, by the task rules themselves (``tasks.next_free_id``, ``usable_open_ids``)."""
    key, read = schema2.filing_key(target), _reader(target.base)
    try:
        book = tasks.existing_task_files(target.base, target.loaded)
    except tasks.TaskFilesRefusal as exc:
        raise schema2.Refused(schema2.status_of(exc), str(exc), 1) from exc
    return TaskIds(key, tasks.next_free_id(key, book, read), tasks.usable_open_ids(book, read))


def task_role(target: schema2.Target) -> Optional[str]:
    """The task block a handoff of ``target`` files into: on an arc the ARC's task-append role — never the shared
    one, whatever the arc's file holds (VD1) — outside any arc the shared one; ``None`` when the register has none."""
    scope = "arc" if target.arc else "shared"
    return next((name for name, spec in target.register.items()
                 if spec.get("scope") == scope and is_task_append(target.register, name)), None)


def task_block(target: schema2.Target) -> Tuple[Optional[str], List[str]]:
    """``(the task role the draft ends with, the warning when it ends with none)``: ``task_role``'s block when its
    file holds it; else LEFT OUT, named with its file (A3) — never refused, never switched to another block."""
    role = task_role(target)
    if role is None:
        return None, []
    try:
        _located(target.base, target.register[role])
    except _NotThere as exc:
        return None, [f"the task block of role '{role}' is left out of the draft: {exc} — file a task in "
                      f"{target.register[role]['file']} once it holds its block"]
    return role, []


def _seed(request: Request) -> Optional[harvest.Seed]:
    """What ``st-harvest`` would print for this handoff, as a value; ``None`` for an amend, which writes no entry."""
    if request.amend:
        return None
    try:
        return harvest.seed_for(request.roots, request.register, request.arc)
    except harvest.SeedFailed as failed:
        return harvest.Seed((), None, (*failed.notes, failed.error.stderr.strip()))


def seeded_subjects(seed: Optional[harvest.Seed]) -> List[str]:
    """The subjects ``what_was_done`` is seeded with — one bullet each: the seed's, but those quoting a marker."""
    return [subject for subject in (seed.subjects if seed else ()) if not block_markers(subject)]


# ---- the text ------------------------------------------------------------------------------------------------------

def _the_draft(target: schema2.Target, regions: Sequence[Copied], seed: Optional[harvest.Seed],
               task: Optional[str]) -> Draft:
    """The draft as written: the entry's slots empty but ``what_was_done``, one bullet per seeded subject; no ``next``
    on an arc, which keeps its Next in its own region."""
    subjects = seeded_subjects(seed)
    slots = tuple((name, "\n".join(f"- {subject}" for subject in subjects) if name == "what_was_done" else "")
                  for name in ENTRY_SLOTS if not (name == "next" and target.arc is not None))
    return Draft("", slots, tuple(regions), task, "")


def subjects_left_out(seed: Optional[harvest.Seed]) -> List[str]:
    """A warning for each seeded subject that quotes a block marker: an entry may hold none (``schema2.build_entry``),
    so it is left out of ``what_was_done`` — kept, it would refuse every draft over a commit nobody can reword."""
    return [f"commit subject {subject!r} is left out of what_was_done: it quotes a block marker, which a session "
            f"entry may not hold — credit that commit in words" for subject in (seed.subjects if seed else ())
            if block_markers(subject)]


def _with_placeholders(made: Made, amend: bool) -> Draft:
    """The draft as the stage's check reads it: every empty required slot, the title and one task line filled — the
    task line only in a task block the draft carries; an amend's that carries none checks off an id its JSON offers
    (4.2-10, mend 5)."""
    draft, ids = made.draft, made.ids
    slots = tuple((name, value or (PLACEHOLDER if name in ("summary", "context") else f"- {PLACEHOLDER}"))
                  for name, value in draft.slots)
    task = f"- [ ] {ids.next_id} {PLACEHOLDER}\n" if draft.task_role else ""
    checkoffs = f"[{ids.open_ids[0]}]" if amend and not draft.task_role else "[]"
    return Draft(PLACEHOLDER, slots, draft.regions, draft.task_role, task, checkoffs)


def rendered(draft: Draft, amend: bool) -> str:
    """The draft's text WITHOUT its head lines: frontmatter, then the blocks — the entry, the regions, the task block
    last (the entry last when there is no task block); for an amend the task block alone."""
    front = ([] if amend else [f"session_title: {draft.title}".rstrip()]) + [f"checkoffs: {draft.checkoffs}"]
    task = [f"## role: {draft.task_role}\n{draft.task_text}"] if draft.task_role else []
    regions = [f"## role: {r.role} base: {r.base}\n{r.interior}\n" for r in draft.regions]
    entry = [] if amend else [_entry_block(draft.slots)]
    blocks = [*entry, *regions, *task] if task or amend else [*regions, *entry]
    return "---\n" + "".join(f"{line}\n" for line in front) + "---\n" + "".join(blocks)


def _entry_block(slots: Sequence[Tuple[str, str]]) -> str:
    return "## role: log-entry\n\n" + "".join(f"### {name}\n{value + chr(10) if value else ''}\n"
                                              for name, value in slots)


def stamped(request: Request, text: str, seed: Optional[harvest.Seed]) -> str:
    """``text`` (no head lines) with its head lines: the stamp FIRST — whose body hash covers everything else, the
    other head lines included — then what staging does with the file and where ``what_was_done`` was seeded from."""
    others = [CONSUMED] + ([] if seed is None else [_seed_sentence(seed, request.arc)])
    return with_head(text, [stamp_line(request, with_head(text, others)), *others])


def _seed_sentence(seed: harvest.Seed, arc: Optional[str]) -> str:
    """One sentence: how many bullets ``what_was_done`` holds, from which boundary — the one ``st-harvest [--arc]``
    takes — or harvest's fallback; what else harvest said, in parentheses."""
    command = f"`st-harvest{f' --arc {arc}' if arc else ''}`"
    where = (f"after {seed.boundary[:12]}, the boundary {command} takes" if seed.boundary else
             f"of the last {harvest.FALLBACK_COUNT}, which {command} lists when it finds no handoff commit to start "
             f"after")
    others = [" ".join(note.split()) for note in seed.notes if note != harvest.FALLBACK_NOTE]
    said = f" ({'; '.join(others)})" if others else ""
    return f"what_was_done is seeded with the subjects of {len(seeded_subjects(seed))} commit(s) {where}{said}."


def with_head(text: str, head: Sequence[str]) -> str:
    """``text`` (no head lines) with ``head`` after its frontmatter, then one blank line."""
    front, body = _split_after_front(text)
    return front + "".join(f"{line}\n" for line in head) + "\n" + body


def _split_after_front(text: str) -> Tuple[str, str]:
    """``(text up to and with its closing ---, the rest)``."""
    lines = text.splitlines(keepends=True)
    fences = [at for at, line in enumerate(lines) if line.strip() == "---"]
    close = fences[1] + 1 if len(fences) > 1 else 0
    return "".join(lines[:close]), "".join(lines[close:])


# ---- the stamp -----------------------------------------------------------------------------------------------------

def without_stamp(text: str) -> Tuple[str, Optional[Stamp]]:
    """``(text without its stamp line, the stamp)`` — the stamp is the first head line (between the frontmatter and
    the first role header) of the stamp's shape; ``(text, None)`` when there is none."""
    front, rest = _split_after_front(text)
    lines = rest.splitlines(keepends=True)
    head = next((at for at, line in enumerate(lines) if ROLE_LINE.match(line)), len(lines))
    at = next((at for at in range(head) if STAMP.match(lines[at].rstrip("\n"))), None)
    if at is None:
        return text, None
    stamp = Stamp(*STAMP.match(lines[at].rstrip("\n")).groups())
    return front + "".join(lines[:at] + lines[at + 1:]), stamp


def fingerprint(text: str) -> str:
    """The hash a draft's stamp carries: of its whole text but the stamp line — the frontmatter and the other head
    lines included, so an edit of the title, the checkoffs or a note typed among the head lines counts (A2)."""
    return _hash(without_stamp(text)[0].encode("utf-8"))


def stamp_of(text: str) -> Optional[Stamp]:
    """The stamp among ``text``'s head lines, or ``None``."""
    return without_stamp(text)[1]


def _hash(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()[:16]


def register_hash(registry: Path) -> str:
    """The hash of the register FILE's bytes — the one a stamp carries; ``""`` when it cannot be read."""
    try:
        return _hash(registry.read_bytes())
    except OSError:
        return ""


# ---- what the stage says of a stamped payload (AB-D37, "Claude's, told") -------------------------------------------

def refuse_the_other_kind(text: str, path: Path, arc: Optional[str], amend: bool, where: Where) -> None:
    """A handoff's draft staged with ``--amend``, or an amend's without it, is refused in ONE sentence that says which
    draft it is and the stage that matches (A5, K14) — before ``validate`` would name every region. Nothing for a
    payload with no stamp, nor for one the author made the other kind by hand — a handoff's draft cut down to its task
    block: its shape (``is_an_amend``) and its stamp disagree, and it is staged as the flag says (4.2-10, a4)."""
    stamp = stamp_of(text)
    if stamp is None or (stamp.kind == AMEND) == amend or is_an_amend(text) == amend:
        return
    which, what = ("an amend's draft (`st-handoff --draft --amend` wrote it)", "an amend") if stamp.kind == AMEND \
        else ("a handoff's draft (`st-handoff --draft` wrote it)", "a handoff")
    raise schema2.Refused("validation_failed", (
        f"{path} is {which}, staged {'with' if amend else 'without'} --amend — stage it as {what}: "
        f"`st-handoff --payload \"{path}\"{command_flags(arc, stamp.kind == AMEND, where)}`"), 2)


def register_changed(text: str, registry: Path, register: Register, arc: Optional[str], where: Where) -> str:
    """The clause a ROLE refusal of a STAMPED payload gains when the register file changed since its draft — a role
    the register no longer has, one now ``nomodel``, a base on a role that no longer replaces (C2); "" otherwise. Its
    remedy runs as printed with the draft still there (C1, K12): move the payload aside, then draft again."""
    stamp = stamp_of(text)
    if stamp is None or stamp.register == register_hash(registry) or not roles_the_register_refuses(text, register):
        return ""
    return (f" — and the register ({registry}) changed since this payload was drafted: move this payload aside, then "
            f"draft again (`st-handoff --draft{command_flags(arc, stamp.kind == AMEND, where)}`) and carry its edits "
            f"over")


def roles_the_register_refuses(text: str, register: Register) -> List[str]:
    """The roles of the payload ``text`` that the REGISTER refuses: one it does not name, one that is ``nomodel``,
    one carrying a base while it does not replace; none for a text that does not parse."""
    try:
        payload = parse(text, schema=2)
    except PayloadError:
        return []
    refused = [role for role in payload.blocks
               if role not in register or register[role].get("write_mode") == "nomodel"]
    return refused + [role for role in payload.bases
                      if role in register and register[role].get("write_mode") != "replace"]


def as_written(text: str, arc: Optional[str]) -> str:
    """The clause a validation refusal gains when the payload is the draft AS WRITTEN (its text still hashes to its
    stamp): what it must have filled, by the draft's own KIND — a task or a checkoff for an amend's draft (a checkoff
    alone when it holds no task block), the slots of a handoff's; "" otherwise."""
    stamp = stamp_of(text)
    if stamp is None or stamp.body != fingerprint(text):
        return ""
    if stamp.kind == AMEND:
        return (" — this is the draft as `st-handoff --draft --amend` wrote it: "
                f"{'file a task in its task block or ' if sections(text) else ''}list ids in `checkoffs:`, then "
                f"stage it")
    try:
        empty = slots_to_fill(parse(text, schema=2), arc)
    except PayloadError:
        return ""
    return f" — this is the draft as `st-handoff --draft` wrote it: fill {', '.join(empty)}, then stage it" \
        if empty else ""


def slots_to_fill(payload, arc: Optional[str]) -> List[str]:
    """The required values ``payload`` leaves empty: the title, the summary, what was done, and — outside an arc —
    the Next."""
    entry = payload.entry
    wanted = [("session_title", payload.session_title.strip()), ("summary", entry and entry.summary),
              ("what_was_done", entry and entry.what_was_done)]
    wanted += [] if arc is not None else [("next", entry and entry.next)]
    return [name for name, value in wanted if not value]


def drafted_before(text: str, roots: Roots, register: Register, arc: Optional[str], where: Where) -> List[str]:
    """The warning a stamped payload's stage gives of the commits since its draft (4.2-10, mend 1): those a handoff
    would credit now that its ``what_was_done`` was seeded without (``_credited_since``), by their subjects — or, when
    the drafted HEAD is no ancestor of this one, that the history no longer holds it, and no count: a rewritten commit
    would read as a new one. Nothing for a payload with no seeded ``what_was_done``: an amend's draft, or an amend."""
    stamp = stamp_of(text)
    if stamp is None or stamp.head == "none" or stamp.kind == AMEND or is_an_amend(text):
        return []
    drafted = f"this payload was drafted at {stamp.head}"
    if not harvest.is_ancestor(roots.project, stamp.head):
        listed = f"`st-harvest{command_flags(arc, False, Where(where.repo_root))}`"
        return [f"{drafted}, which this checkout's history no longer holds (an amend, a rebase, a reset or a switch of "
                f"branch came since): compare its what_was_done with what {listed} lists"]
    try:
        since = _credited_since(stamp.head, roots, register, arc)
    except schema2.StoreError as failed:
        return [f"{drafted}; which commits a handoff credits since could not be asked: {failed}"]
    return [f"{drafted}; {len(since)} commit(s) a handoff credits came since, which its "
            f"what_was_done was seeded without: {', '.join(repr(subject) for subject in since)}"] if since else []


def _credited_since(head: str, roots: Roots, register: Register, arc: Optional[str]) -> List[str]:
    """The subjects harvest would credit NOW that commit ``head``'s history lacks — by the rule its seed is made by
    (``harvest.seed_for``): what another handoff credited meanwhile is behind the boundary. Where that rule is by
    subject, a handoff's own commit, which the listing can hold beside a merged one, is no work; where it is by files
    (an arc's usable record) the listing alone decides, as ``st-harvest --arc`` prints it — a commit of code whose
    subject only looks like a handoff's is named (4.2-12). Raises ``StoreError``, in git's words."""
    try:
        seed = harvest.seed_for(roots, register, arc, after=head)
    except (harvest.SeedFailed, harvest.GitError, subprocess.CalledProcessError) as exc:
        raise schema2.StoreError(on_one_line(getattr(exc, "stderr", None) or str(exc))) from exc
    if seed.by_files:
        return list(seed.subjects)
    return [subject for subject in seed.subjects if not subject.startswith(harvest.HANDOFF_PREFIX)]


def stamp_line(request: Request, unstamped: str) -> str:
    """The stamp of the draft ``unstamped`` — its whole text but this line (``fingerprint``)."""
    head = request.repos.project.head() or "none"
    return (f"st-handoff --draft: engine {sessiontracking.__version__}, {AMEND if request.amend else FULL} draft, "
            f"project HEAD {head[:12]}, register {register_hash(request.registry)}, body {fingerprint(unstamped)}")
