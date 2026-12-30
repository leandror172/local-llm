"""``st-arc start`` / ``adopt`` / ``bind`` / ``close``: each writes ONE commit, or leaves everything as
it was (session-arcs step 1.8, slices B and C; ARC-D8, ARC-D11, ARC-D13, AB-D14, AB-D22).

**The shape of every writing command** (AB-D22 (1)): every refusal runs before the first change;
then each change is one git step pushed with its own undo (``_Undo``); any failure unwinds them in
reverse and is reported with what, if anything, could not be undone (``Unwound``). The commit names
its paths (``ArcGit.commit_paths``), so a file the user staged stays staged and out of it. Its
subject starts ``chore(session-arc): `` — never ``chore(session-handoff): session ``, the legacy
harvest boundary.

- **start** — ``check_new_arc``; the branch point (``--from``, else the remote's default branch
  ``refs/remotes/origin/HEAD``, refused when unset — and refused when the LOCAL branch of that name
  holds commits the remote one lacks, saying both ways to choose); the new branch (``--branch``, else
  the arc's name) must be a valid name nobody has. In place: an unborn branch and uncommitted changes
  to tracked files are refused (the checkout switches); steps: create the branch, switch to it.
  With ``--worktree``: a configured tracking root INSIDE the project is refused (``SESSION_TRACKING_ROOT``
  and ``sessiontracking.root`` hold one absolute path EVERY worktree shares — the new worktree's arc
  would land in this checkout; a root no setting names is found by each worktree in its own checkout,
  AB-D26; an EXTERNAL store is shared by design, AB-D25), and so is a folder that
  exists or has no parent; steps: create the branch, add the worktree. Then, IN THE NEW CHECKOUT: its
  register is read (in-repo the branch point's; under an external root the STORE's, the one this
  checkout read — schema 1 is refused, and undone), ``check_new_arc`` runs again there (the branch
  point's tracked text is what the key's ids will live beside), and the scaffold is written and committed.
  ``last_handoff_head`` is the branch point: the commit the scaffold is committed on top of.
- **adopt** — the current branch becomes the arc; nothing moves. No ``last_handoff_head``: the
  first harvest falls back to the legacy boundary (step 5.3). Allowed on the remote's default branch,
  with a warning.
- **bind** — writes only ``branch:``. Like adopt, refused on a detached HEAD and on a branch with no commit
  yet (``_current_branch_with_a_commit``). Already bound here: ``unchanged``, no commit — and no look at
  the other refs. Refused when another ref moved the arc in a commit this branch lacks (AB-D23's
  check, ``arcs.elsewhere``; T-154 (a)).
- **close** — on the arc's BOUND branch only (refused detached, elsewhere — saying ``bind`` moves it —
  when already closed, and when another ref moved the arc in a commit this branch lacks: AB-D23's
  check, made before the plan). Moves the arc's open tasks to the shared task-append region keeping their
  ids (``closing``: the move, found-by-property destination, and the conservation proof, all run
  before anything is written), sets ``status: closed`` and nothing else, and commits the files it
  wrote. Its clean-tree precondition covers exactly those: ``arc.yaml``, and when a task moves, both
  task files — which therefore are committed, so the undo restores all three from HEAD. What it
  prints is resolved BEFORE the transaction: nothing may raise after the commit.

**Two repositories** (session-arcs step 3.4; AB-D25): ``Checkout`` holds the PROJECT's adapter — branches,
worktrees, the branch point, the current branch, ``last_handoff_head`` — and the STORE's — the clean
checks, ``is_committed``, stage, commit, unstage, restore, and the commit a command reports. Under an
external tracking root (``Roots.is_external``) the store is the tracking root's own repository, checked
usable first (``store.usable.check_usable_store``); in-repo it IS the project's adapter. Under an external
root no ref holds an arc (``keys.refs_hold_arcs``: the folder is the only place read), AB-D23 is not
asked by ``bind`` or ``close`` (``_news_elsewhere``, the one place that asks), an arc the store has not
committed is said to be just that (``_uncommitted_in_the_store``: no branch to merge or check out), and
the project gets no commit and no file: ``start`` makes its branch (and worktree) there and commits the
scaffold in the store, whose undo unwinds both.

**What is said there** (T-175; the user's rulings of 2026-12-12): three sentences give a reason that holds only
where the tracking files are — each asks ONE small function for its words, which asks ``keys.refs_hold_arcs``:
what binding past an unmerged branch would do (``_harm_of_binding_now``), why close runs on the bound branch
(``_why_close_runs_there``), and where close's commit is (``_closed_sentence``, chosen before the transaction).
The RULES are the same in both layouts. A refusal never tells its reader to delete a branch: it says to ask the user.

**A sync tool's conflicted copies** (session-arcs step 3.3; AB-D28 (4)): a copy of a file the command USES
refuses it — ``bind``: the arc's ``arc.yaml``; ``close``: any file of the arc, and, when tasks move, the shared
task file. ``start`` and ``adopt`` write only new files, so this check never refuses them. Every copy that does not
refuse is a warning. They are looked for once per command, before anything changes. Where git cannot say whether a
look-alike is tracked, ``bind`` and ``close`` are refused (``_copies_here``); ``start`` and ``adopt`` say so in a
warning and go on (``_copy_warnings``). Before all of them, each says — once — that the checkout holds a register it
does not read (``_warnings_here``; AB-D33 (1)): ``start`` of the checkout it was run in, ``adopt`` before its
default-branch warning, ``bind`` in both its answers, ``close`` in its JSON and on stderr.

Undo order matters and is the stack's: unstage, remove the files, remove the folders this made, then
switch back (in place) or remove the worktree, then delete the branch — only while it still points at
the branch point. The switch's and the worktree's undos are pushed BEFORE their step and judge by
state: with a failing post-checkout hook, both steps take effect and still exit 1 (measured).
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date
from pathlib import Path
from typing import Callable, Collection, Dict, List, Mapping, Optional, Tuple

from sessiontracking import fileio
from sessiontracking.arc import ArcError, ArcMeta, load_arc, write_arc
from sessiontracking.arcs import closing, elsewhere
from sessiontracking.arcs.gitops import ArcGit, GitStepError
from sessiontracking.arcs.keys import (
    NO_BRANCH_READ, NOT_FETCHED, WORKING_TREE, ArcScan, arc_name_as_its_folder_spells, check_new_arc, refs_hold_arcs,
    scan_arcs,
)
from sessiontracking.arcs.scaffold import scaffold_arc
from sessiontracking.conflicts import (
    ConflictedCopy, CopiesUnknown, conflicted_copies, owner_of_arc, partition, refusal_sentence, warnings_of,
)
from sessiontracking.handoff.tasks import TASK_ID_SHAPE
from sessiontracking.register import (
    LocatorError, Register, RegistryError, arc_folder, arc_metadata_file, instantiate, load_register,
)
from sessiontracking.register.locator import task_ids_on, task_lines
from sessiontracking.register.schema import ARC_FILE, refuse_misspelled_roles
from sessiontracking.roots import (
    DEFAULT_DIRNAME, TRACKING_DIRNAME, RootError, Roots, check_v1_register_fits, resolve_roots,
    unread_register_warnings,
)
from sessiontracking.store.usable import check_usable_store

#: Every commit an arc command makes starts with this — never with the handoff's subject prefix.
SUBJECT_PREFIX = "chore(session-arc): "
REMOTE = "origin"
#: ``--worktree`` given without a path: the sibling ``../<repo-folder>-<arc>`` (AB-D22 (4)).
SIBLING = object()


class ArcCommandRefusal(Exception):
    """The arc command cannot run here as asked; the message says what to do. ``status`` is the
    JSON status its family is reported under."""

    status = "arc_error"


class BranchRefusal(ArcCommandRefusal):
    """The branch, or the branch point, is not one an arc can start on or bind."""

    status = "branch_error"


class CheckoutRefusal(ArcCommandRefusal):
    """The checkout (or a worktree's folder) is not in a state the command may change."""

    status = "checkout_error"


class Unwound(Exception):
    """A step failed after the command began changing things. Everything it made was undone, unless
    ``left`` says what could not be."""

    def __init__(self, cause: Exception, left: List[str]):
        super().__init__(str(cause))
        self.cause, self.left = cause, left


@dataclass(frozen=True)
class Outcome:
    """What a writing command did — the CLI prints it as JSON."""

    status: str                          # "committed", or "unchanged" (bind, already bound here)
    arc: str
    key: str
    branch: str
    commit: Optional[str] = None
    worktree: Optional[str] = None
    warnings: Tuple[str, ...] = ()
    next: str = ""
    reason: str = ""


@dataclass(frozen=True)
class Checkout:
    """One checkout's roots, register (schema 2) and its two git adapters (module doc): ``project`` — the
    checkout's own repository — and ``store`` — the repository the tracking files are committed in."""

    roots: Roots
    register: Register
    project: ArcGit
    store: ArcGit

    @classmethod
    def of(cls, roots: Roots, register: Register) -> "Checkout":
        """The store's adapter runs in the tracking root only when that root is external
        (``Roots.is_external``); in-repo it IS the project's — one repository, nothing can differ."""
        project = ArcGit(roots.project)
        return cls(roots, register, project=project,
                   store=ArcGit(roots.tracking) if roots.is_external else project)

    def scan(self) -> ArcScan:
        """Every arc this checkout can see (``keys.scan_arcs``): on the project's refs and in the
        working tree in-repo; in the store's folder alone under an external root (``refs_hold_arcs``)."""
        return scan_arcs(self.project, self.arcs_folder, on_refs=refs_hold_arcs(self.roots))

    @property
    def arcs_folder(self) -> Path:
        return self.roots.tracking / self.register.layout.arcs

    def arc_file(self, name: str) -> Path:
        return self.roots.tracking / arc_metadata_file(self.register, name)

    def arc_dir(self, name: str) -> Path:
        return self.roots.tracking / arc_folder(self.register, name)


@dataclass(frozen=True)
class BranchPoint:
    commit: str
    label: str          # as the user, or the remote's HEAD, named it: "feat/x", "origin/main"


# ---- the checkout ---------------------------------------------------------------------------------

def open_checkout(project: Path) -> Checkout:
    """``project``'s roots and register; refuses a register that is not schema 2, and a tracking root
    that is no usable store (``store.usable.check_usable_store``; nothing to check in-repo)."""
    checkout = _read_checkout(project)
    require_schema_2(checkout.register)
    return checkout


def _open_checkout_for(project: Path, name: str) -> Tuple[Checkout, str]:
    """``open_checkout(project)``, and the arc ``name`` as its folder spells it (``keys.arc_name_as_its_folder_spells``;
    T-194, AB-D31 (4)) — what ``bind`` and ``close`` carry into their checks, commit subjects and answers, in whatever
    letter case it was typed. Asked where the roots and the register are already in hand: no git process more."""
    here = open_checkout(project)
    return here, arc_name_as_its_folder_spells(here.roots, here.register, name)


def _read_checkout(project: Path) -> Checkout:
    roots = resolve_roots(project)
    register = _load_register(roots)
    check_v1_register_fits(roots, register)
    check_usable_store(roots)
    return Checkout.of(roots, register)


def _load_register(roots: Roots) -> Register:
    """The register. When it cannot be read and the tracking root is no usable store, THAT is the
    refusal — a stale pointer says so, not "File not found: …/registry.yaml" (as ``st-handoff``). A
    register that loads is checked for its schema first: schema 1 keeps its own refusal of any root."""
    try:
        return load_register(roots.registry, schemas=(1, 2))
    except RegistryError:
        check_usable_store(roots)
        raise


def require_schema_2(register: Register) -> None:
    if register.version != 2:
        raise RegistryError(
            f"arcs need register schema 2; this repository's register is schema {register.version}, "
            f"which has no tracking arcs. Move the register to schema 2 first.")


# ---- start --------------------------------------------------------------------------------------

def start(project: Path, name: str, key: str, *, from_ref: Optional[str] = None, branch: Optional[str] = None,
          worktree=None, title: Optional[str] = None, today: Callable[[], date] = date.today) -> Outcome:
    """A new arc on a new branch — see the module doc. ``worktree``: ``None`` (in place), ``SIBLING``
    or a path."""
    here = open_checkout(project)
    if worktree is not None:
        _refuse_a_shared_root(here.roots)
    _refuse_a_blank_title(title)
    _check_new(here, key, name)
    point = branch_point(here.project, from_ref)
    branch = branch or name
    _refuse_a_branch_name(here.project, branch)
    plan = _StartPlan(name, key, branch, point, title, today, _warnings_here(here, _copy_warnings(here)))
    if worktree is None:
        _refuse_an_unborn_branch(here.project, "start")
        _refuse_tracked_changes(here.project)
        return _transaction(lambda undo: _start_in_place(here, plan, undo))
    path = worktree_path(project, name, worktree)
    _refuse_a_worktree_folder(path)
    return _transaction(lambda undo: _start_in_a_worktree(here, plan, path, undo))


@dataclass(frozen=True)
class _StartPlan:
    name: str
    key: str
    branch: str
    point: BranchPoint
    title: Optional[str]
    today: Callable[[], date]
    warnings: Tuple[str, ...]     # of the checkout `start` was run in, looked for before it changes anything


def _start_in_place(here: Checkout, plan: _StartPlan, undo: "_Undo") -> Outcome:
    came_from = _where(here.project)
    _create_branch(here.project, plan, undo)
    # Pushed BEFORE the step: a failing post-checkout hook makes `git switch` exit 1 AFTER switching.
    undo.push(f"switch back to {came_from[1]}", lambda: _return_to(here.project, came_from))
    here.project.switch(plan.branch)
    commit = _scaffold_at_the_branch_point(here.roots.project, plan, undo)
    return _started(plan, commit, None, f"this checkout is now on branch '{plan.branch}'. Hand off with "
                                        f"`st-handoff --payload <file> --arc {plan.name}`.")


def _start_in_a_worktree(here: Checkout, plan: _StartPlan, path: Path, undo: "_Undo") -> Outcome:
    _create_branch(here.project, plan, undo)
    # Pushed BEFORE the step, as the switch's is: `git worktree add` also exits 1 after adding it.
    undo.push(f"remove the worktree {path}", lambda: _remove_worktree_if_there(here.project, path))
    here.project.add_worktree(path, plan.branch)
    commit = _scaffold_at_the_branch_point(path, plan, undo)
    return _started(plan, commit, path, f"start the harness in {path} — branch '{plan.branch}' is checked "
                                        f"out there, and this checkout did not move.")


def _create_branch(git: ArcGit, plan: _StartPlan, undo: "_Undo") -> None:
    git.create_branch(plan.branch, plan.point.commit)
    undo.push(f"delete the branch {plan.branch}", lambda: _delete_if_unmoved(git, plan.branch, plan.point.commit))


def _scaffold_at_the_branch_point(root: Path, plan: _StartPlan, undo: "_Undo") -> str:
    """In the new checkout at ``root``: its own register, the checks again, the scaffold, the commit
    (in its store); ``last_handoff_head`` is the new checkout's PROJECT HEAD — the branch point."""
    there = _branch_point_checkout(root, plan.point)
    # The checks again, in the new checkout: in-repo its register, arcs and text are the branch point's.
    # Under an external root the register and the arcs folder are the store's — the SAME folder the
    # first check read — so what this run adds is the branch point's PROJECT text, where the key's ids
    # would become ambiguous; the store's half repeats the first answer.
    _check_new(there, plan.key, plan.name)
    meta = ArcMeta(key=plan.key, status="open", branch=plan.branch, created=plan.today(), title=plan.title,
                   last_handoff_head=there.project.head())
    files = scaffold_arc(there.register, plan.name, meta)
    return _commit_new_files(there, files, f"{SUBJECT_PREFIX}start {plan.name} ({plan.key})", undo)


def _branch_point_checkout(root: Path, point: BranchPoint) -> Checkout:
    try:
        checkout = _read_checkout(root)
    except RegistryError as exc:
        raise BranchRefusal(f"the branch point {point.label} has no register this can read: {exc}") from exc
    if checkout.register.version != 2:
        raise BranchRefusal(
            f"the branch point's register is schema {checkout.register.version} ({point.label}) — an arc "
            f"lives on its branch, and arcs need register schema 2 there. Pass --from a commit whose "
            f"register is schema 2.")
    return checkout


def _started(plan: _StartPlan, commit: str, worktree: Optional[Path], next_step: str) -> Outcome:
    return Outcome("committed", plan.name, plan.key, plan.branch, commit,
                   worktree=str(worktree) if worktree else None, warnings=plan.warnings, next=next_step)


def branch_point(git: ArcGit, from_ref: Optional[str]) -> BranchPoint:
    """Where a new arc's branch starts: ``--from``, else the remote's default branch."""
    if from_ref is not None:
        commit = git.commit_of(from_ref)
        if commit is None:
            raise BranchRefusal(f"--from {from_ref!r} names no commit here ({NOT_FETCHED}) — name a branch, "
                                f"tag or commit this clone has.")
        return BranchPoint(commit, from_ref)
    return _remote_default(git)


def _remote_default(git: ArcGit) -> BranchPoint:
    ref = git.remote_default_ref(REMOTE)
    commit = git.commit_of(ref) if ref else None
    if commit is None:
        raise BranchRefusal(
            f"no default branch is known for the remote '{REMOTE}' (refs/remotes/{REMOTE}/HEAD is not set, "
            f"or names nothing) — pass --from <branch> to say where the arc starts, or set it with "
            f"`git remote set-head {REMOTE} --auto`.")
    label = ref[len("refs/remotes/"):]
    _refuse_a_local_branch_ahead(git, ref, label)
    return BranchPoint(commit, label)


def _refuse_a_local_branch_ahead(git: ArcGit, ref: str, label: str) -> None:
    """``origin/main`` is the default, but the local ``main`` holds commits it lacks: which is meant?"""
    local = label.split("/", 1)[1]
    if git.commit_of(f"refs/heads/{local}") is None:
        return
    ahead = git.count_missing(f"refs/heads/{local}", from_=ref)
    if ahead:
        raise BranchRefusal(
            f"your local branch '{local}' holds commits the remote's default branch lacks ({ahead} not in "
            f"{label}) — starting from {label} would leave them out of the arc's branch. Say which is "
            f"meant: --from {local} (with them) or --from {label} (without them).")


def _refuse_a_branch_name(git: ArcGit, branch: str) -> None:
    if not git.is_branch_name(branch):
        raise BranchRefusal(f"{branch!r} is not a valid branch name — pass another with --branch.")
    if git.commit_of(f"refs/heads/{branch}") is not None:
        raise BranchRefusal(
            f"branch '{branch}' already exists — an arc starts on a new branch. Pass another name with "
            f"--branch; to make an existing branch an arc, check it out and run `st-arc adopt`.")


def _refuse_tracked_changes(git: ArcGit) -> None:
    changes = git.tracked_changes()
    if changes:
        shown = "; ".join(line.strip() for line in changes[:3]) + ("; …" if len(changes) > 3 else "")
        raise CheckoutRefusal(
            f"this checkout has uncommitted changes to tracked files ({shown}) — start switches it to the "
            f"new branch. Commit or stash them, or pass --worktree, which leaves this checkout alone.")


def worktree_path(project: Path, name: str, worktree) -> Path:
    """The sibling ``../<repo-folder>-<arc>`` for ``SIBLING``, else the path given, made absolute."""
    if worktree is SIBLING:
        return project.parent / f"{project.name}-{name}"
    return Path(worktree).expanduser().absolute()


def _refuse_a_worktree_folder(path: Path) -> None:
    if path.exists():
        raise CheckoutRefusal(f"{path} already exists — a worktree is added at a new folder. Pass "
                              f"--worktree <another path>.")
    if not path.parent.is_dir():
        raise CheckoutRefusal(f"{path.parent} does not exist — create it first, or pass another "
                              f"--worktree path.")


def _refuse_a_shared_root(roots: Roots) -> None:
    """A tracking root INSIDE the project set by the environment or git config is ONE absolute path for
    every worktree of the clone (ARC-D9): the new worktree's arc would be written to this checkout's
    folder. A root no setting names is found by each worktree in its own checkout (AB-D26), and an EXTERNAL
    store is shared by every worktree on purpose (AB-D25): both allowed."""
    if roots.source is not None and not roots.is_external:
        raise RootError(
            f"the tracking root is set by {roots.source} — one absolute path, and every worktree of this "
            f"clone shares it, so the new worktree's arc would be written into this checkout's folder. "
            f"--worktree needs an in-repo root that no setting names, so that each worktree finds its own "
            f"{TRACKING_DIRNAME}/ or {DEFAULT_DIRNAME}/, or an external tracking store "
            f"(`st-tracking init --external <path>`), which every worktree shares by design.")


# ---- adopt --------------------------------------------------------------------------------------

def adopt(project: Path, name: str, key: str, *, title: Optional[str] = None,
          today: Callable[[], date] = date.today) -> Outcome:
    """The current branch becomes a new arc; nothing moves — see the module doc."""
    here = open_checkout(project)
    branch = _current_branch_with_a_commit(here.project, "adopt")
    _refuse_a_blank_title(title)
    _check_new(here, key, name)
    _refuse_an_open_arc_bound_here(here, branch)
    warnings = _warnings_here(here, _default_branch_warnings(here.project, branch, name))
    warnings += _copy_warnings(here)
    files = scaffold_arc(here.register, name, ArcMeta(key=key, status="open", branch=branch,
                                                       created=today(), title=title))
    message = f"{SUBJECT_PREFIX}adopt {name} ({key})"
    return _transaction(lambda undo: Outcome(
        "committed", name, key, branch, _commit_new_files(here, files, message, undo), warnings=warnings,
        next=f"hand off with `st-handoff --payload <file> --arc {name}`."))


def _default_branch_warnings(git: ArcGit, branch: str, name: str) -> Tuple[str, ...]:
    ref = git.remote_default_ref(REMOTE)
    if ref is None or ref != f"refs/remotes/{REMOTE}/{branch}":
        return ()
    return (f"'{branch}' is the remote's default branch: every handoff here that names no arc is refused "
            f"until arc '{name}' closes or is bound to another branch (`st-arc bind {name}` there).",)


# ---- bind ---------------------------------------------------------------------------------------

def bind(project: Path, name: str) -> Outcome:
    """Move an existing arc to the current branch, writing only ``branch:`` — see the module doc."""
    here, name = _open_checkout_for(project, name)
    arc_file = _arc_file_of(here, name)
    branch = _current_branch_with_a_commit(here.project, "bind")
    _require_committed_here(here, name, arc_file, branch)
    warnings = _warnings_here(here, warnings_of(_copies_allowing(here, files=[arc_file])))
    _require_unchanged(here.store, arc_file)
    meta = _open_record(name, arc_file)
    if meta.branch == branch:
        return Outcome("unchanged", name, meta.key, branch, warnings=warnings,
                       reason=f"arc '{name}' is already bound to branch '{branch}' — nothing to do.")
    _refuse_an_open_arc_bound_here(here, branch)
    _refuse_an_unmerged_branch(here.project, here.roots, name, meta.branch, branch)
    _refuse_binding_an_arc_moved_on_elsewhere(name, _news_elsewhere(here, arc_file, meta))
    message = f"{SUBJECT_PREFIX}bind {name} ({meta.key}) to {branch}"
    return _transaction(lambda undo: Outcome(
        "committed", name, meta.key, branch, _commit_rewrite(here, arc_file, replace(meta, branch=branch),
                                                             message, undo),
        warnings=warnings, next=f"hand off with `st-handoff --payload <file> --arc {name}`."))


def _arc_file_of(here: Checkout, name: str) -> Path:
    try:
        return here.arc_file(name)
    except RegistryError as exc:
        raise ArcCommandRefusal(f"{exc} — bind takes the arc's FOLDER name.") from exc


def _require_committed_here(here: Checkout, name: str, arc_file: Path, branch: str) -> None:
    if here.store.is_committed(arc_file):
        return
    if not refs_hold_arcs(here.roots):
        raise _uncommitted_in_the_store(here.roots, name, arc_file, then="bind")
    places = [where for folder in here.scan().folders if folder.name == name
              for where in folder.where if where != WORKING_TREE]
    found = f"it is on {', '.join(places)}" if places else "no branch this clone has holds it"
    raise ArcCommandRefusal(
        f"arc '{name}' is not committed on branch '{branch}' ({arc_file} is not in HEAD) — {found}. Merge "
        f"the branch that holds it into '{branch}', then bind. ({NOT_FETCHED}.)")


def _require_unchanged(git: ArcGit, arc_file: Path) -> None:
    if not git.is_clean([arc_file]):
        raise CheckoutRefusal(f"{arc_file} has uncommitted changes — bind rewrites it and commits it alone. "
                              f"Commit or discard them first.")


def _open_record(name: str, arc_file: Path) -> ArcMeta:
    """The arc's record, for ``bind``: refused when it cannot be read, or says the arc is closed."""
    meta = _readable(arc_file)
    _refuse_closed(meta, name, arc_file)
    return meta


def _readable(arc_file: Path) -> ArcMeta:
    try:
        return load_arc(arc_file)
    except ArcError as exc:
        raise ArcCommandRefusal(f"{exc} — it cannot be read, so the arc cannot be bound. Fix the file and "
                                f"commit it, then bind.") from exc


def _refuse_closed(meta: ArcMeta, name: str, arc_file: Path) -> None:
    if meta.status != "open":
        raise ArcCommandRefusal(
            f"arc '{name}' is closed — closing moved its open tasks to the shared file. If it really "
            f"continues, set `status: open` in {arc_file}, commit it, then bind.")


def _refuse_an_unmerged_branch(git: ArcGit, roots: Roots, name: str, old: str, branch: str) -> None:
    """The branch the arc records — local, or a remote-tracking copy — holds commits HEAD lacks. What binding
    now would do is said as it is where the tracking files are (``_harm_of_binding_now``); the refs read are the
    PROJECT's in both layouts, so the note is ``NOT_FETCHED`` in both."""
    ahead = [(ref, git.count_missing(ref)) for ref in git.branch_refs() if _names_branch(ref, old)]
    ahead = [(ref, count) for ref, count in ahead if count]
    if ahead:
        held = ", ".join(f"{ref}: {count}" for ref, count in ahead)
        raise ArcCommandRefusal(
            f"the branch arc '{name}' is bound to, '{old}', holds commits this branch lacks ({held}) — "
            f"bound here now, {_harm_of_binding_now(roots)}. Merge it into '{branch}' first (if its work "
            f"landed another way, such as a squash, the branch is a leftover — ask the user before deleting "
            f"it), then bind. ({NOT_FETCHED}.)")


def _harm_of_binding_now(roots: Roots) -> str:
    """What binding an arc past its old branch's unmerged commits would do. In-repo each branch carries the arc's
    entries, so two branches could number the next one alike. Under an external root (no ref holds an arc) the
    numbers come from the store's one folder: what is lost is the arc's tie to the commits left on that branch."""
    if refs_hold_arcs(roots):
        return "two branches could mint the arc's next entry numbers"
    return "the arc would leave those commits behind on a branch it no longer names"


def _refuse_binding_an_arc_moved_on_elsewhere(name: str, news: List[elsewhere.Sighting]) -> None:
    """AB-D23's refusal, in ``bind``'s words (T-154 (a)): ``news`` (``_news_elsewhere``) says another ref
    bound or closed the arc in a commit this branch lacks, so this checkout's record — the one ``bind``
    would rewrite — is not the arc's latest."""
    if news:
        raise ArcCommandRefusal(
            f"arc '{name}' has moved on elsewhere: {elsewhere.says(news)} — a change this branch's "
            f"history lacks. Bound here too, two branches would each say the arc is theirs. Merge "
            f"`{elsewhere.short(news[0][0])}` into this branch first, then bind (a closed arc is first "
            f"reopened, `status: open`). {elsewhere.leftover(news)} ({NOT_FETCHED}.)")


def _names_branch(ref: str, branch: str) -> bool:
    """Whether ``ref`` is the local branch ``branch`` or a remote-tracking copy of it."""
    if ref == f"refs/heads/{branch}":
        return True
    parts = ref.split("/", 3)
    return ref.startswith("refs/remotes/") and len(parts) == 4 and parts[3] == branch


# ---- close --------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Closed:
    """What ``close`` did — the CLI prints it as JSON, and readably on stderr."""

    arc: str
    key: str
    branch: str
    commit: str
    moved: Tuple[str, ...]                    # each moved task's text, in order
    moved_ids: Tuple[str, ...]
    destination: Optional[Tuple[str, str]]    # (file, role) the tasks moved to; None when none moved
    regions: Tuple[closing.ShownRegion, ...]
    warnings: Tuple[str, ...]                 # `_warnings_here`: an unread register, the copies it did not stop for
    headline: str                             # the terminal's first line: what closed, and where the commit is


@dataclass(frozen=True)
class _ClosePlan:
    """Everything close writes, computed and proved before anything is: ``{path: new text}`` for each
    task file it changes, and what it moves."""

    texts: Dict[Path, str]
    moved: Tuple[str, ...]
    destination: Optional[Tuple[str, str]]


def close(project: Path, name: str) -> Closed:
    """Close arc ``name`` on its bound branch — see the module doc."""
    here, name = _open_checkout_for(project, name)
    refuse_misspelled_roles(here.register, source=str(here.roots.registry), whole_roles=True)  # close reads regions
    arc_file = _arc_file_to_close(here, name)
    branch = _branch_to_close_on(here.project)
    _require_the_arc_here(here, name, arc_file, branch)
    meta = _record_open_on(here.roots, branch, name, arc_file)
    copies = _copies_allowing(here, arc=name)
    _require_clean_to_close(here.store, [arc_file])
    _refuse_closing_an_arc_moved_on_elsewhere(name, _news_elsewhere(here, arc_file, meta))
    own = instantiate(here.register, name)
    plan = _close_plan(here, own, copies)
    regions, say_closed = _what_close_prints(here, own, plan)
    message = f"{SUBJECT_PREFIX}close {name} ({meta.key})"
    commit = _transaction(lambda undo: _commit_close(here, plan, arc_file, replace(meta, status="closed"),
                                                     message, undo))
    return Closed(name, meta.key, branch, commit, plan.moved, tuple(closing.task_ids(plan.moved)), plan.destination,
                  tuple(regions), _warnings_here(here, warnings_of(copies)), say_closed(name, meta.key, branch, commit))


def _what_close_prints(here: Checkout, own: Register,
                       plan: _ClosePlan) -> Tuple[List[closing.ShownRegion], Callable[[str, str, str, str], str]]:
    """What close prints once it has committed, resolved BEFORE it changes anything (module doc): the arc's
    regions as the commit will hold them, and the sentence its terminal output opens with (``_closed_sentence``)."""
    regions = closing.arc_regions(own, lambda rel: _text_to_commit(here.roots.tracking / rel, plan.texts))
    return regions, _closed_sentence(here.roots)


def _closed_sentence(roots: Roots) -> Callable[[str, str, str, str], str]:
    """How a terminal is told what was closed: a function of the arc's name, key, branch and commit. In-repo the
    commit is on the arc's branch; under an external root (no ref holds an arc) it is in the store, and the
    branch is only what the arc is bound to. Chosen before the transaction — saying it afterwards asks nothing."""
    return _closed_on_its_branch if refs_hold_arcs(roots) else _closed_in_the_store


def _closed_on_its_branch(name: str, key: str, branch: str, commit: str) -> str:
    return f"closed arc '{name}' ({key}) on branch '{branch}' — commit {commit[:12]}"


def _closed_in_the_store(name: str, key: str, branch: str, commit: str) -> str:
    return f"closed arc '{name}' ({key}), bound to branch '{branch}' — commit {commit[:12]} in the tracking store"


def _arc_file_to_close(here: Checkout, name: str) -> Path:
    try:
        return here.arc_file(name)
    except RegistryError as exc:
        raise ArcCommandRefusal(f"{exc} — close takes the arc's FOLDER name.") from exc


def _branch_to_close_on(git: ArcGit) -> str:
    branch = git.current_branch()
    if branch is None:
        raise BranchRefusal("this checkout has no branch (a detached HEAD) — `st-arc close` runs on the branch "
                            "the arc is bound to. Check that branch out, then close.")
    return branch


def _require_the_arc_here(here: Checkout, name: str, arc_file: Path, branch: str) -> None:
    if here.store.is_committed(arc_file):
        return
    if not refs_hold_arcs(here.roots):
        raise _uncommitted_in_the_store(here.roots, name, arc_file, then="close")
    places = [where for folder in here.scan().folders if folder.name == name
              for where in folder.where if where != WORKING_TREE]
    found = f"it is on {', '.join(places)}" if places else "no branch this clone has holds it"
    raise ArcCommandRefusal(
        f"arc '{name}' is not on branch '{branch}' ({arc_file} is not in HEAD) — {found}. close runs on the "
        f"arc's bound branch, which holds its folder: check that branch out, then close. ({NOT_FETCHED}.)")


def _record_open_on(roots: Roots, branch: str, name: str, arc_file: Path) -> ArcMeta:
    """The arc's record, for ``close``: refused when it cannot be read, or says the arc is closed or bound to
    another branch than ``branch`` (``roots``: why that rule holds is said as it is where the files are)."""
    meta = _readable_to_close(arc_file)
    _refuse_closing_twice(meta, name, arc_file)
    _refuse_another_branch(meta, name, branch, roots)
    return meta


def _readable_to_close(arc_file: Path) -> ArcMeta:
    try:
        return load_arc(arc_file)
    except ArcError as exc:
        raise ArcCommandRefusal(f"{exc} — it cannot be read, so the arc cannot be closed. Fix the file and "
                                f"commit it, then close.") from exc


def _refuse_closing_twice(meta: ArcMeta, name: str, arc_file: Path) -> None:
    if meta.status != "open":
        raise ArcCommandRefusal(
            f"arc '{name}' is already closed ({arc_file}) — its open tasks moved to the shared task file "
            f"when it closed. Nothing to do.")


def _refuse_another_branch(meta: ArcMeta, name: str, branch: str, roots: Roots) -> None:
    if meta.branch != branch:
        raise ArcCommandRefusal(
            f"arc '{name}' is bound to branch '{meta.branch}', not '{branch}' — close runs on the arc's "
            f"bound branch, {_why_close_runs_there(roots)}. Check out '{meta.branch}' and close "
            f"there; or, if that branch was merged here and the arc lives on here, move it first with "
            f"`st-arc bind {name}`, then close.")


def _why_close_runs_there(roots: Roots) -> str:
    """Why close runs on the arc's bound branch. In-repo that branch holds the arc's newest tasks and entries.
    Under an external root (no ref holds an arc) one folder holds them whatever branch is checked out: the rule
    is the one every command that writes an arc keeps."""
    if refs_hold_arcs(roots):
        return "where its tasks and entries are current"
    return "as every command that writes an arc does"


def _refuse_closing_an_arc_moved_on_elsewhere(name: str, news: List[elsewhere.Sighting]) -> None:
    """AB-D23's refusal, in ``close``'s words (T-154 (a)): this checkout's record says open and bound here,
    and ``news`` (``_news_elsewhere``) says another ref bound or closed the arc in a commit this branch
    lacks. Refused BEFORE the plan: the plan would be made from task files the arc has left."""
    if news:
        raise ArcCommandRefusal(
            f"arc '{name}' has moved on elsewhere: {elsewhere.says(news)} — a change this branch's "
            f"history lacks. Closing here would move tasks from files the arc has left, and the merge "
            f"back would conflict. Merge `{elsewhere.short(news[0][0])}` into this branch first: the "
            f"arc is then closed here too, or bound to the branch to close it on. {elsewhere.leftover(news)} "
            f"({NOT_FETCHED}.)")


def _close_plan(here: Checkout, own: Register, copies: List[ConflictedCopy]) -> _ClosePlan:
    """The task files' new texts, refused and proved before anything is written. ``copies``: the conflicted
    copies of files that are not the arc's — one of the shared task file refuses once a task moves there."""
    task = closing.arc_task_file(own)
    arc_tasks = here.roots.tracking / task.file if task else None
    if arc_tasks is None or not arc_tasks.is_file():
        return _ClosePlan({}, (), None)
    arc_before = fileio.read_text(arc_tasks)
    arc_after, moved = closing.without_open_tasks(arc_before)
    if not moved:
        return _ClosePlan({}, (), None)
    role = _destination(here.register, len(moved))
    spec = own[role]
    shared = _shared_task_file(here, spec, role, copies)
    _require_clean_to_close(here.store, [arc_tasks, shared])
    shared_before = fileio.read_text(shared)
    _refuse_ids_the_shared_file_holds(moved, shared_before, spec["file"])
    shared_after = _appended(shared_before, spec, role, moved)
    closing.prove_conserved(arc_before, arc_after, shared_before, shared_after, spec)
    return _ClosePlan({arc_tasks: arc_after, shared: shared_after}, tuple(moved), (spec["file"], role))


def _destination(register: Register, count: int) -> str:
    """THE shared task-append role — the setup's error when there is none, or several."""
    roles = closing.task_append_destinations(register)
    if not roles:
        raise RegistryError(
            f"the arc has {count} open task(s) to move, but no shared role files tasks — none appends "
            f"(write_mode append) to the shared task file. Add one to the register, or finish the tasks "
            f"or remove them first; then close.")
    if len(roles) > 1:
        raise RegistryError(
            f"several shared roles file tasks — {', '.join(map(repr, roles))} all append to the shared task "
            f"file — so close cannot choose where the arc's open tasks go. Keep one in the register, then "
            f"close.")
    return roles[0]


def _shared_task_file(here: Checkout, spec: Mapping, role: str, copies: List[ConflictedCopy]) -> Path:
    """The file the arc's open tasks move to: refused when one of ``copies`` is its copy, or it is missing."""
    path = here.roots.tracking / spec["file"]
    _refuse_for(partition(copies, files=[path])[0])
    if not path.is_file():
        raise RegistryError(
            f"the shared task file {spec['file']} does not exist (role '{role}') — the arc's open tasks move "
            f"there. Create it and commit it, then close.")
    return path


def _appended(shared_text: str, spec: Mapping, role: str, moved: List[str]) -> str:
    """The shared task file with the moved tasks appended — refused, in close's words, when the file
    has no region for the role (its block markers missing or doubled): the file's state, not a bug."""
    try:
        return closing.appended_to_region(shared_text, spec, moved)
    except LocatorError as exc:
        raise ArcCommandRefusal(
            f"the shared task file {spec['file']} has no region for role '{role}' to take the arc's open "
            f"tasks ({exc}). Fix the file and commit it, then close.") from exc


def _require_clean_to_close(git: ArcGit, paths: List[Path]) -> None:
    dirty = [path for path in paths if not git.is_clean([path])]
    if len(dirty) == 1:
        raise CheckoutRefusal(f"{dirty[0]} has uncommitted changes — close rewrites it and commits it. Commit "
                              f"or discard them first.")
    if dirty:
        raise CheckoutRefusal(f"{', '.join(map(str, dirty))} have uncommitted changes — close rewrites them and "
                              f"commits them. Commit or discard them first.")


def _refuse_ids_the_shared_file_holds(moved: List[str], shared_text: str, file: str) -> None:
    """Cannot happen by construction — ids are unique across task files — so a hand edit did it."""
    held = {task_id for line in task_lines(shared_text) for task_id in task_ids_on(line.group(), TASK_ID_SHAPE)}
    for task_id in closing.task_ids(moved):
        if task_id in held:
            raise ArcCommandRefusal(
                f"task {task_id} is already on a task line of {file} — moving the arc's open {task_id} there "
                f"would give one id two tasks. Ids are unique by construction, so a hand edit made this: "
                f"renumber one of them (commit that), then close.")


def _text_to_commit(path: Path, texts: Dict[Path, str]) -> Optional[str]:
    """The text ``path`` will hold once close commits: its new text, else what it holds now."""
    if path in texts:
        return texts[path]
    return fileio.read_text(path) if path.is_file() else None


def _commit_close(here: Checkout, plan: _ClosePlan, arc_file: Path, meta: ArcMeta, message: str,
                  undo: "_Undo") -> str:
    """Write the task files and ``arc.yaml`` and commit them alone; undone by restoring them from
    HEAD (the precondition proved each one committed and clean)."""
    written = [*plan.texts, arc_file]
    undo.push(f"restore {', '.join(map(str, written))}", lambda: here.store.restore_head(written))
    for path, text in plan.texts.items():
        fileio.write_text(path, text)
    write_arc(arc_file, meta)
    here.store.stage(written)
    here.store.commit_paths(message, written)
    return here.store.head()


# ---- what the commands share ----------------------------------------------------------------------

def _refuse_a_blank_title(title: Optional[str]) -> None:
    """``--title ""`` was reported as this package's own bug (T-284)."""
    if title is not None and not title.strip():
        raise ArcCommandRefusal(f"--title {title!r} is blank: give the arc a title, or leave --title out and its "
                                f"folder name is shown.")


def _check_new(checkout: Checkout, key: str, name: str) -> None:
    check_new_arc(key, name, register=checkout.register, roots=checkout.roots,
                  project=checkout.project, store=checkout.store)


def _warnings_here(here: Checkout, said: Tuple[str, ...]) -> Tuple[str, ...]:
    """What a command says of the checkout ``here``: a register it holds and does not read FIRST
    (``roots.unread_register_warnings``; AB-D33 (1)), then ``said`` — its other warnings, in their order."""
    return unread_register_warnings(here.roots, here.register) + said


def _copy_warnings(here: Checkout) -> Tuple[str, ...]:
    """What ``start`` and ``adopt`` say of the conflicted copies here — or that git cannot say which of them it
    tracks: they use none of the files, so neither refuses them."""
    try:
        return warnings_of(conflicted_copies(here.roots.tracking, here.register))
    except CopiesUnknown as exc:
        return (str(exc),)


def _copies_here(here: Checkout) -> List[ConflictedCopy]:
    """Every sync tool's conflicted copy under the tracking root (``conflicts.conflicted_copies``), or a refusal
    when git cannot say which of them it tracks."""
    try:
        return conflicted_copies(here.roots.tracking, here.register)
    except CopiesUnknown as exc:
        raise CheckoutRefusal(str(exc)) from exc


def _copies_allowing(here: Checkout, *, arc: Optional[str] = None,
                     files: Collection[Path] = ()) -> List[ConflictedCopy]:
    """The conflicted copies here that let the command go on — its warnings; one of a file it uses (every file of
    ``arc``, the single ``files``: ``conflicts.partition``) refuses it."""
    copies = _copies_here(here)
    owners = [] if arc is None else [owner_of_arc(arc, copies, here.roots.tracking, here.register)]
    refusing, others = partition(copies, owners=owners, files=files)
    _refuse_for(refusing)
    return others


def _refuse_for(copies: List[ConflictedCopy]) -> None:
    """Refuse when there is any of ``copies``, each a copy of a file the command uses."""
    if copies:
        raise CheckoutRefusal(refusal_sentence(copies))


def _uncommitted_in_the_store(roots: Roots, name: str, arc_file: Path, *, then: str) -> ArcCommandRefusal:
    """What ``bind`` and ``close`` say of an arc whose record the STORE has not committed, when no ref
    holds an arc (an external root). The in-repo advice — merge, or check out, the branch that holds it —
    is false there: no branch of the project is involved, and no ref was read."""
    return ArcCommandRefusal(
        f"arc '{name}' has no committed record in the tracking store: {arc_file} is not in the HEAD of the "
        f"store at {roots.tracking}. Either '{name}' is not an arc's name — `st-arc list` shows the arcs "
        f"there are — or its file was never committed: commit it in the store, then {then}. ({NO_BRANCH_READ}.)")


def _news_elsewhere(here: Checkout, arc_file: Path, meta: ArcMeta) -> List[elsewhere.Sighting]:
    """AB-D23's question — which refs bound or closed the arc in a commit this branch lacks? — asked HERE
    for ``bind`` and for ``close``; each words its own refusal of the answer."""
    # NOT asked where no ref holds an arc — an external root (AB-D25), as the handoff (``schema2.resolve``):
    # one shared folder holds ONE record of each arc, and no ref of the project holds another — nothing
    # elsewhere moved.
    if not refs_hold_arcs(here.roots):
        return []
    return elsewhere.news_elsewhere(here.project, arc_file, meta)


def _current_branch_with_a_commit(git: ArcGit, command: str) -> str:
    """The branch ``adopt`` and ``bind`` bind the arc to — refused when HEAD is detached, and when the branch
    has no commit yet: both commit on top of one. Asked before anything else about HEAD (an unborn project
    branch under an external root otherwise reached git's raw ``bad revision``, or a binding committed to it)."""
    branch = _require_a_branch(git, command)
    _refuse_an_unborn_branch(git, command)
    return branch


def _require_a_branch(git: ArcGit, command: str) -> str:
    branch = git.current_branch()
    if branch is None:
        raise BranchRefusal(f"this checkout has no branch (a detached HEAD) — an arc binds a branch. Create "
                            f"or check out one, then run `st-arc {command}` again.")
    return branch


def _refuse_an_unborn_branch(git: ArcGit, command: str) -> None:
    if git.head() is None:
        raise BranchRefusal(f"this checkout's branch has no commit yet — `st-arc {command}` commits on top "
                            f"of one, and undoes itself by returning to it. Commit something first.")


def _refuse_an_open_arc_bound_here(here: Checkout, branch: str) -> None:
    """One branch holds at most one OPEN arc: a handoff there that names no arc is refused, and one
    naming an arc must name the bound one. Read from the working tree, as the handoff reads it.
    (``bind`` asks only once the arc it moves is known NOT to be bound here.)"""
    for name, meta in _arcs_in_working_tree(here):
        if meta.status == "open" and meta.branch == branch:
            raise ArcCommandRefusal(
                f"branch '{branch}' is already bound to the open arc '{name}' — a branch holds one open "
                f"arc. Close it, or bind it to another branch, or run this on another branch.")


def _arcs_in_working_tree(here: Checkout) -> List[Tuple[str, ArcMeta]]:
    if not here.arcs_folder.is_dir():
        return []
    arcs = []
    for folder in sorted(entry for entry in here.arcs_folder.iterdir() if (entry / ARC_FILE).is_file()):
        try:
            arcs.append((folder.name, load_arc(folder / ARC_FILE)))
        except ArcError as exc:
            raise ArcCommandRefusal(f"{exc} — it cannot be read, so it cannot be shown NOT to be bound to "
                                    f"this branch. Fix the file first.") from exc
    return arcs


# ---- the transaction ------------------------------------------------------------------------------

class _Undo:
    """The undo of every change made so far, newest last."""

    def __init__(self) -> None:
        self._steps: List[Tuple[str, Callable[[], None]]] = []

    def push(self, what: str, step: Callable[[], None]) -> None:
        self._steps.append((what, step))

    def unwind(self) -> List[str]:
        """Run every undo, newest first, each even when an earlier one failed; what failed, said."""
        left = []
        for what, step in reversed(self._steps):
            try:
                step()
            except Exception as exc:
                left.append(f"{what}: {exc}")
        self._steps.clear()
        return left


def _transaction(body: Callable[[_Undo], Outcome]) -> Outcome:
    undo = _Undo()
    try:
        return body(undo)
    except Exception as exc:
        raise Unwound(exc, undo.unwind()) from exc


def _commit_new_files(checkout: Checkout, files: Dict[str, str], message: str, undo: _Undo) -> str:
    """Create ``files`` (paths under the tracking root) — never over anything — stage them, commit
    them alone. Returns the commit."""
    paths = [_create(checkout.roots.tracking / rel, text, undo) for rel, text in files.items()]
    undo.push("unstage the new files", lambda: checkout.store.unstage_new(paths))
    checkout.store.stage(paths)
    checkout.store.commit_paths(message, paths)
    return checkout.store.head()


def _create(path: Path, text: str, undo: _Undo) -> Path:
    for folder in _missing_folders(path.parent):
        folder.mkdir()
        undo.push(f"remove the folder {folder}", lambda folder=folder: _remove_if_empty(folder))
    fileio.create_text(path, text)
    undo.push(f"remove {path}", lambda: path.unlink(missing_ok=True))
    return path


def _missing_folders(folder: Path) -> List[Path]:
    """The folders on the way to ``folder`` that do not exist yet, outermost first."""
    missing = []
    while not folder.exists():
        missing.append(folder)
        folder = folder.parent
    return list(reversed(missing))


def _remove_if_empty(folder: Path) -> None:
    if folder.is_dir() and not any(folder.iterdir()):
        folder.rmdir()


def _commit_rewrite(checkout: Checkout, path: Path, meta: ArcMeta, message: str, undo: _Undo) -> str:
    """Rewrite one committed ``arc.yaml`` and commit it alone; undone by restoring it from HEAD."""
    undo.push(f"restore {path}", lambda: checkout.store.restore_head([path]))
    write_arc(path, meta)
    checkout.store.stage([path])
    checkout.store.commit_paths(message, [path])
    return checkout.store.head()


def _where(git: ArcGit) -> Tuple[str, str]:
    branch = git.current_branch()
    return ("branch", branch) if branch else ("detached", git.head())


def _return_to(git: ArcGit, where: Tuple[str, str]) -> None:
    """Back where the checkout was — judged by where it IS, not by git's exit code: a failing
    post-checkout hook makes a switch that happened exit 1."""
    kind, name = where
    try:
        git.switch(name) if kind == "branch" else git.switch_detached(name)
    except GitStepError:
        if _where(git) != where:
            raise


def _remove_worktree_if_there(git: ArcGit, path: Path) -> None:
    if path.exists():
        git.remove_worktree(path)


def _delete_if_unmoved(git: ArcGit, branch: str, commit: str) -> None:
    tip = git.commit_of(f"refs/heads/{branch}")
    if tip is None:
        return
    if tip != commit:
        raise GitStepError(f"branch '{branch}' now points at {tip}, not the branch point {commit}: left in place")
    git.delete_branch(branch)
