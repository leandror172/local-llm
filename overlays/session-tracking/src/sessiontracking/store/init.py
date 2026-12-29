"""``st-tracking init --external`` — make or adopt an external tracking store (session-arcs step 3.1;
ARC-D9, ARC-D16, AB-D11, AB-D25).

What a folder is decides what init does (``layout.classify_folder``):

- absent or empty → **created**: the folder (and the git data's parent), ``git init -b main
  --separate-git-dir=<data>``, a ``.gitignore`` holding ``!*.md``, ``!*.yaml``, ``local/`` and ``*.st-tmp``
  and the starter's files (``starter.starter_files``: a schema-2 register, ``resume.yaml``, ``context.md``,
  ``tasks.md``; row 4.7, AB-D33 (4)), one commit of them. The first two lines take the store's files back
  from a global ignore of the user's; a ``.gitignore`` that is there already gets the other two alone;
- a store whose git data is there → **adopted**: never ``git init`` — the pointer only, plus the
  first commit when an earlier run stopped before it. A store with no commit yet is a creation to
  finish: it may hold its ``.gitignore`` and starter files with the package's bytes, nothing else; the
  starter files it lacks are written and that first commit holds them all;
- a store whose git data is gone → refused in 3.2's sentence; with ``--fresh-history`` its dead
  one-line pointer file is replaced and a new history starts over EVERY file the folder holds (the one
  place init stages everything: an untracked tracking file would fail the handoff's clean-tree check) —
  **except a sync tool's conflicted copies** (T-201, ruled 2026-12-12): a committed file is no copy to the
  check that looks for them (``conflicts``), so committing one would hide it for good. They are left out and
  named in a warning, a file of the user's own that only looks like one included: the lost history alone
  could tell;
- anything else (a file, a repository with its git data inside, a non-empty folder that is no store,
  a ``.git`` file that is no pointer) → refused.

**The setting is the whole clone's** (the user's ruling of 2026-12-21): init refuses a clone that tracks in-repo — this
work tree's register, or, where the clone has no pointer yet, one ANOTHER work tree of the clone holds
(``clone.worktrees``, already in hand: no branch is scanned and no process more). A pointer that is set already is read
by every work tree, so a re-run, an adoption or a repoint asks nothing new (4.2-12). The refusal names the ways on,
each the user's choice: removing that work tree, where git will, and setting the pointer by hand, which leaves the
question unasked from any work tree (4.2-14).

**Every refusal runs before the first change** (``plan``); then the steps run (``carry_out``) and
**nothing is undone**: a step that fails reports what exists and the same command completes it — the
steps converge, because a run stopped part-way leaves a state the next run reads as "a store with no
commit yet" and finishes. **The clone's pointer is set LAST**, so a failed run never leaves a clone
pointing at a half-made store. **The starter is seeded only by a first commit that is no fresh
history:** never into a store init adopts with a commit, and never under ``--fresh-history`` — what
those hold is the user's. The package's starter is read while planning, so a file it lacks stops init
before anything changes. What init says ``next`` is chosen by what is true of the store: the files
seeded, else whether a register is there.

The git data defaults to ``layout.default_git_data(<repo>)``; init never takes git data that exists
(``git init --separate-git-dir`` silently JOINS two folders given one path — measured, AB-D25) and
never moves a store's (a re-init with another path moves the history). On adopt, an omitted
``--git-data`` means "where the store's pointer file says".
"""

from __future__ import annotations

import os
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, List, Mapping, Optional, Sequence, Tuple

from sessiontracking import fileio
from sessiontracking.conflicts import ConflictedCopy, CopiesUnknown, conflicted_copies, warnings_of
from sessiontracking.gitenv import git_environment
from sessiontracking.register import RegistryError, load_register
from sessiontracking.roots import (
    ENV_VAR, GIT_CONFIG_KEY, RootError, Roots, in_repo_roots, interpret_root_value, path_git_printed,
    read_git_config_root, relative_parts, resolve_roots, same_folder,
)
from sessiontracking.store.ownership import linked_work_tree, work_tree_of_its_own
from sessiontracking.store.layout import (
    DOT_GIT, Folder, FolderKind, GitdirFile, classify_folder, default_git_data, history_missing_message,
    read_gitdir_file, repo_name,
)
from sessiontracking.store.starter import starter_files

IGNORE_FILE = ".gitignore"
#: Taken back first: a repository's own .gitignore outranks a global ignore that may hide the store's files.
TAKEN_BACK = ("!*.md", "!*.yaml")
IGNORED = ("local/", "*.st-tmp")
IGNORE_LINES = (*TAKEN_BACK, *IGNORED)
NEW_STORE_SUBJECT = "chore(session-tracking): a new tracking store"
FRESH_SUBJECT = "chore(session-tracking): a fresh history over {count} existing files"
UNSET_LINE = f"git config --local --unset {GIT_CONFIG_KEY}"

CREATED, ADOPTED, FRESH_HISTORY = "created", "adopted", "fresh_history"
POINTER_SET, POINTER_UNCHANGED, POINTER_REPOINTED = "set", "unchanged", "repointed"
SHOWN_ENTRIES = 5
#: What a fresh history says of the conflicted copies it did not commit; their own sentence follows.
LEFT_OUT = ("not in the new history — the old one is gone, and only it could say whether you had committed them on "
            "purpose: ")
NOT_LOOKED_FOR = "a sync tool's conflicted copies were not looked for, so any is now in the new history: "


# ---- what can go wrong ---------------------------------------------------------------------------------

class NotARepository(Exception):
    """init ran outside any git work tree (``--repo-root`` names none either)."""


class InitRefusal(Exception):
    """A refusal, raised before init changed anything. ``status`` is its JSON status."""
    status = "folder_error"


class FolderRefusal(InitRefusal):
    status = "folder_error"


class GitDataRefusal(InitRefusal):
    status = "git_data_error"


class HistoryMissing(InitRefusal):
    status = "history_missing"


class PointerRefusal(InitRefusal):
    status = "pointer_error"


class GitStepFailed(Exception):
    """A git command init ran failed; the message is the command and git's stderr."""


class InitFailed(Exception):
    """A step failed AFTER init began. Nothing was undone; the message says what exists now."""


# ---- the clone -----------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Clone:
    """The project: the work tree init runs for, its clone's common git dir, and every work tree of
    the clone (main and linked); ``main`` is the one git lists first, which ``git worktree remove`` refuses."""
    top: Path
    common_dir: Path
    worktrees: Tuple[Path, ...]
    main: Optional[Path] = None

    @property
    def name(self) -> str:
        return repo_name(self.common_dir)

    def work_tree_holding(self, path: Path) -> Optional[Path]:
        """The work tree of this clone that ``path`` is in (or is), else ``None``."""
        return next((tree for tree in self.worktrees if _within(path, tree)), None)


def find_clone(start: Path) -> Clone:
    """The clone whose work tree holds ``start``."""
    try:
        top = _git_answers(start, "rev-parse", "--show-toplevel")
    except OSError:
        top = None
    if top is None or top.returncode != 0 or not top.stdout.strip():
        raise NotARepository(f"{start} is not inside a git work tree — run st-tracking in one, or pass --repo-root")
    root = Path(path_git_printed(top.stdout))
    common = (root / path_git_printed(_git(root, "rev-parse", "--git-common-dir"))).resolve()
    listed = [Path(line[len("worktree "):]) for line in _git(root, "worktree", "list", "--porcelain").splitlines()
              if line.startswith("worktree ")]
    return Clone(root, common, tuple(dict.fromkeys([root, *listed])), listed[0] if listed else root)


# ---- the plan: every refusal, before anything changes --------------------------------------------------

@dataclass(frozen=True)
class Plan:
    action: str                       # CREATED / ADOPTED / FRESH_HISTORY
    folder: Path
    git_data: Path
    runs_git_init: bool
    first_commit: bool                # the store has no commit yet (or will have none after git init)
    replaces: Optional[GitdirFile]    # the dead pointer file --fresh-history replaces
    pointer: str                      # POINTER_SET / POINTER_UNCHANGED / POINTER_REPOINTED
    old_pointer: Optional[str]
    warnings: Tuple[str, ...]
    starter: Mapping[str, bytes] = field(default_factory=dict)   # what the first commit seeds; empty: nothing


def plan(clone: Clone, external: Path, *, git_data: Optional[Path], fresh_history: bool,
         environ: Mapping[str, str]) -> Plan:
    """What init will do, or the refusal — reading only, never writing."""
    _refuse_a_folder_in_the_repository(clone, external)
    folder = classify_folder(external)
    _refuse_a_folder_that_is_no_store(folder)
    decision = _decide(clone, folder, git_data, fresh_history)
    _refuse_misplaced_git_data(clone, external, decision.git_data)
    if decision.runs_git_init:
        _refuse_git_data_that_exists(external, decision.git_data)
    _refuse_a_clone_that_tracks_in_repo(clone, external, environ)
    pointer, old, warnings = _plan_pointer(clone, external)
    _refuse_another_work_tree_that_tracks_in_repo(clone, external, pointer)
    return Plan(decision.action, external, decision.git_data, decision.runs_git_init, decision.first_commit,
                decision.replaces, pointer, old, tuple(warnings + _environment_warnings(environ, external)),
                decision.starter)


@dataclass(frozen=True)
class Decision:
    """What the folder's state makes init do — built only through the named constructors below."""
    action: str
    git_data: Path
    runs_git_init: bool
    first_commit: bool
    replaces: Optional[GitdirFile] = None
    starter: Mapping[str, bytes] = field(default_factory=dict)

    @classmethod
    def create(cls, git_data: Path, starter: Mapping[str, bytes]) -> "Decision":
        return cls(CREATED, git_data, runs_git_init=True, first_commit=True, starter=starter)

    @classmethod
    def replace_the_lost_history(cls, git_data: Path, dead_pointer: GitdirFile) -> "Decision":
        return cls(FRESH_HISTORY, git_data, runs_git_init=True, first_commit=True, replaces=dead_pointer)

    @classmethod
    def adopt(cls, git_data: Path) -> "Decision":
        return cls(ADOPTED, git_data, runs_git_init=False, first_commit=False)

    @classmethod
    def finish_the_fresh_history(cls, git_data: Path) -> "Decision":
        return cls(FRESH_HISTORY, git_data, runs_git_init=False, first_commit=True)

    @classmethod
    def finish_the_creation(cls, git_data: Path, starter: Mapping[str, bytes]) -> "Decision":
        return cls(ADOPTED, git_data, runs_git_init=False, first_commit=True, starter=starter)


def _decide(clone: Clone, folder: Folder, explicit: Optional[Path], fresh: bool) -> Decision:
    if folder.kind in (FolderKind.ABSENT, FolderKind.EMPTY):
        if fresh:
            raise FolderRefusal(_nothing_to_replace(folder))
        return Decision.create(explicit or default_git_data(clone.name), starter_files())
    if folder.kind is FolderKind.STORE_DATA_GONE:
        if not fresh:
            raise HistoryMissing(history_missing_message(folder.path, folder.pointer.target))
        return Decision.replace_the_lost_history(explicit or default_git_data(clone.name), folder.pointer)
    return _decide_for_a_store(folder, explicit, fresh)


def _decide_for_a_store(folder: Folder, explicit: Optional[Path], fresh: bool) -> Decision:
    data = folder.pointer.target
    if explicit is not None and not same_folder(explicit, data):
        raise GitDataRefusal(
            f"{folder.path} is a store whose git data is at {data}, not {explicit}: {_DATA_ELSEWHERE}. Run "
            f"without --git-data to adopt it where it is.")
    _refuse_git_data_git_will_not_take(folder.path, data)
    _refuse_a_linked_work_tree(folder.path)
    _refuse_git_data_with_a_work_tree_of_its_own(folder.path)
    if _has_a_commit(folder.path):
        if fresh:
            raise FolderRefusal(_nothing_to_replace(folder))
        return Decision.adopt(data)
    return _finish_an_unborn_store(folder.path, data, fresh)


def _finish_an_unborn_store(folder: Path, data: Path, fresh: bool) -> Decision:
    """A store with no commit yet: an earlier run stopped before its first commit. Under ``--fresh-history``
    every file is the new history's; else it is a creation to finish, which holds nothing but its
    ``.gitignore`` and the starter's files as the package ships them (row 4.7)."""
    if fresh:
        return Decision.finish_the_fresh_history(data)
    starter = starter_files()
    _refuse_an_unborn_store_holding_files(folder, starter)
    return Decision.finish_the_creation(data, starter)


_DATA_ELSEWHERE = "init never moves a store's git data"


def _nothing_to_replace(folder: Folder) -> str:
    return (f"--fresh-history starts a new history over a store whose git data is gone, and {folder.path} is "
            f"{folder.kind.value}: there is no lost history to replace. Run without --fresh-history.")


def _refuse_a_folder_that_is_no_store(folder: Folder) -> None:
    where = folder.path
    if folder.kind is FolderKind.NOT_A_FOLDER:
        raise FolderRefusal(f"{where} is a file, not a folder.")
    if folder.kind is FolderKind.REPOSITORY:
        raise FolderRefusal(
            f"{where} is a git repository with its git data inside it: the git data must live outside the "
            f"tracking folder (ARC-D16 — a sync client can corrupt a .git folder). Name another folder.")
    if folder.kind is FolderKind.UNREADABLE_POINTER:
        raise FolderRefusal(f"{where / DOT_GIT} is a file but no `gitdir:` pointer; init changes nothing there.")
    if folder.kind is FolderKind.FOREIGN:
        raise FolderRefusal(
            f"{where} holds {len(folder.entries)} entries and is no tracking store ({_some(folder.entries)}). "
            f"init takes an absent or empty folder, or a store; nothing overrides this — name another folder.")


def _refuse_a_folder_in_the_repository(clone: Clone, external: Path) -> None:
    tree = clone.work_tree_holding(external)
    if tree is not None:
        raise FolderRefusal(
            f"{external} is inside {tree}, a work tree of this repository: an external store lives outside the "
            f"repository. Name a folder outside it.")


def _refuse_misplaced_git_data(clone: Clone, external: Path, data: Path) -> None:
    if _within(data, external):
        raise GitDataRefusal(
            f"{data} would put the git data inside the tracking folder it versions ({external}); name a local "
            f"folder outside it with --git-data PATH.")
    tree = clone.work_tree_holding(data)
    if tree is not None:
        raise GitDataRefusal(
            f"{data} would put the git data inside a work tree of this repository ({tree}); name a folder "
            f"outside it with --git-data PATH.")


def _refuse_git_data_that_exists(external: Path, data: Path) -> None:
    if os.path.lexists(data):
        raise GitDataRefusal(
            f"{data} already exists and is not this folder's git data: git would silently join {external} to "
            f"whatever history is there. Name another path with --git-data PATH.")


def _refuse_git_data_git_will_not_take(folder: Path, data: Path) -> None:
    done = _git_answers(folder, "rev-parse", "--git-dir")
    if done.returncode != 0:
        said = (done.stderr or done.stdout).strip()
        raise GitDataRefusal(f"{folder / DOT_GIT} names {data}, which git does not take as git data: {said}")


def _refuse_a_linked_work_tree(folder: Path) -> None:
    """A store's git data is its own: its git dir IS its common dir. A linked work tree's ``.git`` is a
    gitdir file too, but it names ``<repo>/.git/worktrees/<name>`` — adopting it would point this clone
    at another repository's branch. (The detection is ``ownership.linked_work_tree``, shared with
    ``usable``; this sentence is init's.)"""
    linked = linked_work_tree(folder)
    if linked is not None:
        raise FolderRefusal(
            f"{folder} is a linked work tree of the repository whose git data is at {linked.common_dir}, not a "
            f"tracking store (its .git names {linked.git_dir}). Name another folder.")


def _refuse_git_data_with_a_work_tree_of_its_own(folder: Path) -> None:
    """A store's git data holds no path back to its folder (ARC-D16; init never sets one). The detection
    is ``ownership.work_tree_of_its_own``, shared with ``usable``; this sentence is init's."""
    value = work_tree_of_its_own(folder)
    if value:
        raise FolderRefusal(
            f"{folder}: its git data names a work tree of its own (core.worktree = {value}). A tracking "
            f"store's git data holds no path back to its folder (ARC-D16 — that is what lets the folder "
            f"move); this looks like a submodule or a repository set up by hand, not a tracking store. "
            f"Name another folder.")


def _refuse_an_unborn_store_holding_files(folder: Path, starter: Mapping[str, bytes]) -> None:
    others = [path for path in dict.fromkeys([*_changed_paths(folder), *starter])
              if path != IGNORE_FILE and not _holds_the_starters_bytes_or_nothing(folder / path, starter.get(path))]
    if others:
        raise FolderRefusal(
            f"{folder} is a tracking store that has no commit yet and holds files besides its .gitignore and "
            f"init's own starter files as the package ships them ({_some(others)}) — an earlier init stopped "
            f"before its first commit. Run with --fresh-history to start the history over them, or move them out "
            f"and run again.")


def _holds_the_starters_bytes_or_nothing(path: Path, shipped: Optional[bytes]) -> bool:
    """Whether ``path`` holds the package's bytes for it, or nothing yet. ``shipped`` is ``None`` for a path
    that is no starter file."""
    if shipped is None:
        return False
    return not os.path.lexists(path) or _bytes_of(path) == shipped


def _bytes_of(path: Path) -> Optional[bytes]:
    """The file's bytes; ``None`` when it cannot be read."""
    try:
        return path.read_bytes()
    except OSError:
        return None


def _refuse_a_clone_that_tracks_in_repo(clone: Clone, external: Path, environ: Mapping[str, str]) -> None:
    """Ruled by the user, 2026-12-21 (Claude's choice since AB-D25). In-repo is either folder the lookup takes
    (``roots.in_repo_roots``; AB-D33): the register named is the one in use."""
    registry = _register_in_repo(clone, environ)
    if registry.is_file():
        raise PointerRefusal(
            f"this clone tracks in-repo: {registry} exists. A pointer to {external} would send every st-* "
            f"command of this clone to a folder with no register; init does not move a repository's tracking.")


def _refuse_another_work_tree_that_tracks_in_repo(clone: Clone, external: Path, pointer: str) -> None:
    """The pointer is one setting for every work tree of the clone (the user's ruling of 2026-12-21): run from a work
    tree older than the register, init would take the others' tracking from them. Asked only where the clone has NO
    pointer yet: one that is set is already read by every work tree, so changing it takes nothing from them (4.2-12).
    A work tree whose folder is gone holds nothing; one whose folder cannot be opened is refused in
    ``roots.in_repo_roots``' words."""
    if pointer != POINTER_SET:
        return
    others = ((tree, in_repo_roots(tree).registry) for tree in clone.worktrees if not same_folder(tree, clone.top))
    tree, registry = next(((tree, found) for tree, found in others if found.is_file()), (None, None))
    if registry is not None:
        raise PointerRefusal(
            f"another work tree of this clone tracks in-repo: {registry} exists. The pointer (git config "
            f"{GIT_CONFIG_KEY}) is the whole clone's setting: naming {external}, it would send that work tree's st-* "
            f"commands there too; init does not move a repository's tracking. {_the_ways_on(clone, tree, external)}")


def _the_ways_on(clone: Clone, tree: Path, external: Path) -> str:
    """What the user may do, each as their choice (4.2-14): remove ``tree`` — git keeps the main one, and a tree that
    holds changes not committed or is locked — then run init again; and, whichever tree it is, set the pointer to
    ``external`` by hand, then run init again: a pointer that names ``external`` already leaves the question above
    unasked, so the second way runs from every work tree, the main one included."""
    if clone.main is not None and same_folder(tree, clone.main):
        removal = "That work tree is the clone's main one, which git does not remove."
    else:
        removal = (f"If that work tree is no longer needed, removing it is your choice — "
                   f"`git -C \"{clone.top}\" worktree remove \"{tree}\"`, which git refuses while it holds changes not "
                   f"committed or is locked — then run init again.")
    return (f"{removal} To put the whole clone on {external} anyway, setting the pointer by hand is your choice — "
            f"`git -C \"{clone.top}\" config --local {GIT_CONFIG_KEY} \"{external}\"` — then run init again; that "
            f"work tree's st-* commands then read {external} too.")


def _register_in_repo(clone: Clone, environ: Mapping[str, str]) -> Path:
    """The register of the in-repo folder the lookup takes. A `.tracking/` that cannot be opened is refused — in
    ``resolve_roots``' own words, and only where it would be asked: where a setting names the root nothing rests on
    that folder (AB-D33 (5)), and `.claude/` is asked alone, as before there was another."""
    try:
        return in_repo_roots(clone.top).registry
    except RootError:
        resolve_roots(clone.top, environ=environ)
        return Roots.in_repo_default(clone.top).registry


def _plan_pointer(clone: Clone, external: Path) -> Tuple[str, Optional[str], List[str]]:
    """(what happens to the pointer, its old value, warnings)."""
    raw = read_git_config_root(clone.top)
    if raw is None or not raw.strip():
        return POINTER_SET, None, []
    try:
        current = interpret_root_value(raw, clone.top, source=f"git config {GIT_CONFIG_KEY}")
    except RootError as exc:
        raise PointerRefusal(f"this clone's pointer cannot be used: {exc} Clear it with `{UNSET_LINE}`, then run "
                             f"init again.")
    if same_folder(current, external):
        return POINTER_UNCHANGED, raw, []
    if not os.path.lexists(current):
        return POINTER_REPOINTED, raw, [f"this clone's pointer named a folder that no longer exists ({raw}); it "
                                        f"now names {external}"]
    raise PointerRefusal(
        f"this clone's pointer (git config {GIT_CONFIG_KEY}) already names another folder, which exists: "
        f"{current}. init does not move a clone away from a store it may be using. If {external} is meant, "
        f"clear the old pointer with `{UNSET_LINE}` and run init again.")


def _environment_warnings(environ: Mapping[str, str], external: Path) -> List[str]:
    value = environ.get(ENV_VAR)
    if value is None or not value.strip():
        return []
    return [f"${ENV_VAR} is set ({value}): it overrides the pointer for every st-* command run with it "
            f"(ARC-D9's lookup order) — unset it for this clone's commands to use {external}"]


# ---- the steps: after the first change nothing is undone ----------------------------------------------

@dataclass(frozen=True)
class Outcome:
    status: str
    root: Path
    git_data: Path
    pointer: str
    commits: int
    seeded: Tuple[str, ...]
    warnings: Tuple[str, ...]
    next: str
    files: Optional[int] = None
    replaced_pointer: Optional[str] = None


@dataclass(frozen=True)
class Made:
    """What the store's steps did: the starter files the first commit seeded, the number of files a fresh
    history committed (``None`` for any other run) and what is said of the files it left out."""
    seeded: Tuple[str, ...] = ()
    files: Optional[int] = None
    warnings: Tuple[str, ...] = ()


def carry_out(clone: Clone, planned: Plan) -> Outcome:
    """Make the store as planned, then set the pointer — LAST. A failing step raises ``InitFailed``."""
    try:
        made = _make_the_store(planned)
        commits = int(_git(planned.folder, "rev-list", "--count", "HEAD").strip())
        _set_the_pointer(clone, planned)
    except (GitStepFailed, OSError) as exc:
        raise InitFailed(_what_exists_now(planned, exc)) from exc
    return Outcome(planned.action, planned.folder, planned.git_data, planned.pointer, commits, made.seeded,
                   planned.warnings + made.warnings, _what_init_says_next(clone, planned.folder, made.seeded),
                   made.files, planned.replaces.line if planned.replaces else None)


def init_external(start: Path, external: Path, *, git_data: Optional[Path] = None, fresh_history: bool = False,
                  environ: Mapping[str, str] = os.environ) -> Outcome:
    """``st-tracking init``: the plan (every refusal), then the steps."""
    clone = find_clone(start)
    return carry_out(clone, plan(clone, external, git_data=git_data, fresh_history=fresh_history, environ=environ))


def _make_the_store(planned: Plan) -> Made:
    """The store's steps, and what they did."""
    if planned.runs_git_init:
        planned.folder.mkdir(parents=True, exist_ok=True)
        planned.git_data.parent.mkdir(parents=True, exist_ok=True)   # git init refuses a missing parent
        if planned.replaces is not None:
            _remove_the_dead_pointer(planned.folder, planned.replaces)
        _git(planned.folder, "init", "-q", "-b", "main", f"--separate-git-dir={planned.git_data}", str(planned.folder))
    if not planned.first_commit:
        return Made()
    _ensure_ignored(planned.folder)
    if planned.action == FRESH_HISTORY:
        copies, warnings = _copies_to_leave_out(planned.folder)
        return Made(files=_commit_everything_but(copies, planned.folder), warnings=warnings)
    return Made(seeded=_commit_the_new_store(planned.folder, planned.starter))


def _remove_the_dead_pointer(folder: Path, expected: GitdirFile) -> None:
    """Unlink ``folder/.git`` — only while it is still the one-line pointer file planned, and its target
    still does not exist. Never a directory: ``read_gitdir_file`` answers ``None`` for anything but a
    regular file."""
    dot_git = folder / DOT_GIT
    if read_gitdir_file(dot_git) != expected or os.path.lexists(expected.target):
        raise FolderRefusal(f"{dot_git} changed while init ran; it was left as it is. Run init again.")
    dot_git.unlink()


def _ensure_ignored(folder: Path) -> None:
    """``.gitignore`` is there and ignores ``IGNORED``: written with ``IGNORE_LINES`` when absent, else the ``IGNORED``
    lines it lacks are appended — what is there is kept byte for byte. ``TAKEN_BACK`` goes into a new file alone: in
    one the user wrote it would take back files they hide, and a fresh history would commit them."""
    path = folder / IGNORE_FILE
    if not os.path.lexists(path):
        fileio.write_text(path, _as_lines(IGNORE_LINES))
        return
    data = path.read_bytes()
    present = {line.strip() for line in data.decode("utf-8", errors="replace").splitlines()}
    missing = [line for line in IGNORED if line not in present]
    if missing:
        separator = b"" if not data or data.endswith(b"\n") else b"\n"
        fileio.write_bytes(path, data + separator + _as_lines(missing).encode("utf-8"))


def _as_lines(lines: Iterable[str]) -> str:
    return "".join(f"{line}\n" for line in lines)


def _commit_the_new_store(folder: Path, starter: Mapping[str, bytes]) -> Tuple[str, ...]:
    """The new store's first commit: its ``.gitignore`` and the starter's files, each one the folder lacks
    written first (``plan`` proved any already there the starter's own). The starter paths it committed."""
    _write_the_starter_files_the_folder_lacks(folder, starter)
    names = (IGNORE_FILE, *starter)
    _git(folder, "add", "--", *names)
    _git(folder, "commit", "-q", "-m", NEW_STORE_SUBJECT, "--", *names)
    return tuple(starter)


def _write_the_starter_files_the_folder_lacks(folder: Path, starter: Mapping[str, bytes]) -> None:
    """Each starter file not in ``folder`` yet, created with the package's bytes — never over a file."""
    for name, data in starter.items():
        path = folder / name
        if not os.path.lexists(path):
            path.parent.mkdir(parents=True, exist_ok=True)
            fileio.create_text(path, data.decode(fileio.ENCODING))


def _copies_to_leave_out(folder: Path) -> Tuple[Sequence[ConflictedCopy], Tuple[str, ...]]:
    """``(the conflicted copies in the folder, what is said of them)``. The register says which files are owned:
    with none there is nothing to be a copy of; one that cannot be read is said, and everything is committed."""
    registry = Roots(folder, folder).registry
    if not registry.is_file():
        return (), ()
    try:
        copies = conflicted_copies(folder, load_register(registry, schemas=(1, 2)))
    except (RegistryError, CopiesUnknown) as exc:
        return (), (f"{NOT_LOOKED_FOR}{exc}",)
    return copies, tuple(f"{LEFT_OUT}{sentence}" for sentence in warnings_of(copies))


def _commit_everything_but(copies: Sequence[ConflictedCopy], folder: Path) -> int:
    """Stage every file the folder holds that is not ignored, ``copies`` aside, and commit them — the fresh
    history; how many they are. (``icase``: the register may spell a folder in another letter case than the disk.
    ``--no-literal-pathspecs``: under an inherited ``GIT_LITERAL_PATHSPECS=1`` git reads the exclude as a file's
    NAME and the ``add`` dies — cloud review U4.)"""
    left_out = [f":(top,exclude,icase,literal){copy.path.relative_to(folder).as_posix()}" for copy in copies]
    _git(folder, "--no-literal-pathspecs", "add", "--all", "--", ".", *left_out)
    count = len([name for name in _git(folder, "ls-files", "-z").split("\0") if name])
    _git(folder, "commit", "-q", "-m", FRESH_SUBJECT.format(count=count))
    return count


def _set_the_pointer(clone: Clone, planned: Plan) -> None:
    if planned.pointer != POINTER_UNCHANGED:
        _git(clone.top, "config", "--local", GIT_CONFIG_KEY, str(planned.folder))


def _what_init_says_next(clone: Clone, folder: Path, seeded: Sequence[str]) -> str:
    """Chosen by what is true of the store (T-216): the starter files it was given, else whether it holds
    a register — never by the status."""
    registry = Roots(clone.top, folder).registry
    if seeded:
        return (f"The store starts with {_in_words(seeded)}. `st-resume` prints where things stand; `st-arc start "
                f"<name> --key <KEY>` opens a line of work. The files are yours to change; commit what you change "
                f"by hand, since a handoff refuses to write into a file that has uncommitted changes.")
    if registry.is_file():
        return f"The store holds a register, `{registry}`; init did not change it."
    return (f"The store holds no register: this clone's st-* commands find none at `{registry}`. init puts the "
            f"starter files only into a store it creates; this one needs a schema-2 register and a resume.yaml of "
            f"its own.")


def _in_words(names: Sequence[str]) -> str:
    """``a``, ``a and b``, ``a, b and c``."""
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}"


def _what_exists_now(planned: Plan, exc: BaseException) -> str:
    """The ``failed`` reason, from the disk as it is now — never from what the run believes it did."""
    facts = "; ".join([*_store_facts(planned), _pointer_fact(planned)])
    return (f"{exc} Nothing was undone. Now: {facts}.{_how_to_restore_the_old_pointer(planned)} Run the same "
            f"command again to complete it once the cause is fixed.")


def _store_facts(planned: Plan) -> List[str]:
    folder = classify_folder(planned.folder)
    data = "exists" if planned.git_data.is_dir() else "does not exist"
    facts = [f"the folder {planned.folder} is {folder.kind.value}", f"the git data {planned.git_data} {data}"]
    if folder.kind is FolderKind.STORE:
        count = _commit_count(planned.folder)
        facts.append("no commit yet" if count == 0 else f"{count} commit(s)")
    return facts


def _pointer_fact(planned: Plan) -> str:
    if planned.pointer == POINTER_UNCHANGED:
        return f"this clone's pointer was not touched (it already names {planned.folder})"
    still = f" (it still says {planned.old_pointer})" if planned.old_pointer else ""
    return f"this clone's pointer was NOT set{still}"


def _how_to_restore_the_old_pointer(planned: Plan) -> str:
    """Only when a fresh history removed the dead pointer file and failed before ``git init`` wrote
    the new one — the one window where a re-run would find a folder that is no store. Measured on git
    2.34.1: a ``git init`` that cannot make the git data has already written the pointer file, so this
    is a fallback for a git that orders it otherwise."""
    if planned.replaces is None or os.path.lexists(planned.folder / DOT_GIT):
        return ""
    return (f" Its old pointer file was removed: to go back, write the line `{planned.replaces.line}` to "
            f"{planned.folder / DOT_GIT}.")


# ---- git, and paths -------------------------------------------------------------------------------------

def _git(cwd: Path, *args: str) -> str:
    """Run ``git <args>`` in ``cwd``; its stdout, or ``GitStepFailed`` naming git's stderr."""
    done = _git_answers(cwd, *args)
    if done.returncode != 0:
        said = (done.stderr or done.stdout).strip() or f"exit status {done.returncode}"
        raise GitStepFailed(f"`git {' '.join(args)}` failed: {said}")
    return done.stdout


def _git_answers(cwd: Path, *args: str) -> subprocess.CompletedProcess:
    """Run a git QUESTION whose exit code is part of the answer; never raises on it."""
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, encoding="utf-8",
                          env=git_environment())


def _has_a_commit(folder: Path) -> bool:
    return _git_answers(folder, "rev-parse", "--verify", "--quiet", "HEAD^{commit}").returncode == 0


def _commit_count(folder: Path) -> int:
    return int(_git(folder, "rev-list", "--count", "HEAD").strip()) if _has_a_commit(folder) else 0


def _changed_paths(folder: Path) -> List[str]:
    """Every path ``git status`` reports — staged, changed or untracked (not ignored)."""
    records = _git(folder, "status", "--porcelain", "-z", "--untracked-files=all").split("\0")
    return [record[3:] for record in records if len(record) > 3]


def _within(path: Path, root: Path) -> bool:
    """``path`` is ``root`` or lies inside it — by identity (``roots.relative_parts``; T-190)."""
    return relative_parts(path, root) is not None


def _some(names) -> str:
    names = list(names)
    return ", ".join(names[:SHOWN_ENTRIES]) + (", …" if len(names) > SHOWN_ENTRIES else "")
