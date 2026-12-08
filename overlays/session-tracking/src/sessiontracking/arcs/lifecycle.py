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
  With ``--worktree``: a configured tracking root is refused (``SESSION_TRACKING_ROOT`` and
  ``sessiontracking.root`` hold one absolute path EVERY worktree shares — the new worktree's arc
  would land in this checkout), and so is a folder that exists or has no parent; steps: create the
  branch, add the worktree. Then, IN THE NEW CHECKOUT: its register is read (the branch point's —
  schema 1 is refused, and undone), ``check_new_arc`` runs again there (the branch point's tracked
  text is what the key's ids will live beside), and the scaffold is written and committed.
  ``last_handoff_head`` is the branch point: the commit the scaffold is committed on top of.
- **adopt** — the current branch becomes the arc; nothing moves. No ``last_handoff_head``: the
  first harvest falls back to the legacy boundary (step 5.3). Allowed on the remote's default branch,
  with a warning.
- **bind** — writes only ``branch:``. Already bound here: ``unchanged``, no commit — and no look at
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

Undo order matters and is the stack's: unstage, remove the files, remove the folders this made, then
switch back (in place) or remove the worktree, then delete the branch — only while it still points at
the branch point. The switch's and the worktree's undos are pushed BEFORE their step and judge by
state: with a failing post-checkout hook, both steps take effect and still exit 1 (measured).
"""

from __future__ import annotations

import os
from dataclasses import dataclass, replace
from datetime import date
from pathlib import Path
from typing import Callable, Dict, List, Mapping, Optional, Tuple

from sessiontracking import fileio
from sessiontracking.arc import ArcError, ArcMeta, load_arc, write_arc
from sessiontracking.arcs import closing, elsewhere
from sessiontracking.arcs.gitops import ArcGit, GitStepError
from sessiontracking.arcs.keys import NOT_FETCHED, WORKING_TREE, check_new_arc, scan_arcs
from sessiontracking.arcs.scaffold import scaffold_arc
from sessiontracking.handoff.tasks import TASK_ID_SHAPE
from sessiontracking.register import (
    LocatorError, Register, RegistryError, arc_folder, arc_metadata_file, instantiate, load_register,
)
from sessiontracking.register.locator import task_ids_on, task_lines
from sessiontracking.register.schema import ARC_FILE
from sessiontracking.roots import (
    ENV_VAR, GIT_CONFIG_KEY, RootError, Roots, check_v1_register_fits, read_git_config_root, resolve_roots,
)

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
    """One checkout's roots, register (schema 2) and git."""

    roots: Roots
    register: Register
    git: ArcGit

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
    outside the project (whose files the arc's commit could not reach)."""
    checkout = _read_checkout(project)
    require_schema_2(checkout.register)
    return checkout


def _read_checkout(project: Path) -> Checkout:
    roots = resolve_roots(project)
    register = load_register(roots.registry, schemas=(1, 2))
    check_v1_register_fits(roots, register)
    _require_tracking_inside(roots)
    return Checkout(roots, register, ArcGit(project))


def require_schema_2(register: Register) -> None:
    if register.version != 2:
        raise RegistryError(
            f"arcs need register schema 2; this repository's register is schema {register.version}, "
            f"which has no tracking arcs. Move the register to schema 2 first.")


def _require_tracking_inside(roots: Roots) -> None:
    try:
        roots.tracking.resolve().relative_to(roots.project.resolve())
    except ValueError:
        raise RootError(
            f"the tracking root {roots.tracking} is outside this repository ({roots.project}). An arc "
            f"command commits its files with the project, so it cannot reach them there — an external "
            f"tracking folder is session-arcs build Phase 3.") from None


# ---- start --------------------------------------------------------------------------------------

def start(project: Path, name: str, key: str, *, from_ref: Optional[str] = None, branch: Optional[str] = None,
          worktree=None, title: Optional[str] = None, today: Callable[[], date] = date.today) -> Outcome:
    """A new arc on a new branch — see the module doc. ``worktree``: ``None`` (in place), ``SIBLING``
    or a path."""
    here = open_checkout(project)
    if worktree is not None:
        _refuse_a_shared_root(project)
    _check_new(here, key, name)
    point = branch_point(here.git, from_ref)
    branch = branch or name
    _refuse_a_branch_name(here.git, branch)
    plan = _StartPlan(name, key, branch, point, title, today)
    if worktree is None:
        _refuse_an_unborn_branch(here.git, "start")
        _refuse_tracked_changes(here.git)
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


def _start_in_place(here: Checkout, plan: _StartPlan, undo: "_Undo") -> Outcome:
    came_from = _where(here.git)
    _create_branch(here.git, plan, undo)
    # Pushed BEFORE the step: a failing post-checkout hook makes `git switch` exit 1 AFTER switching.
    undo.push(f"switch back to {came_from[1]}", lambda: _return_to(here.git, came_from))
    here.git.switch(plan.branch)
    commit = _scaffold_at_the_branch_point(here.roots.project, plan, undo)
    return _started(plan, commit, None, f"this checkout is now on branch '{plan.branch}'. Hand off with "
                                        f"`st-handoff --payload <file> --arc {plan.name}`.")


def _start_in_a_worktree(here: Checkout, plan: _StartPlan, path: Path, undo: "_Undo") -> Outcome:
    _create_branch(here.git, plan, undo)
    # Pushed BEFORE the step, as the switch's is: `git worktree add` also exits 1 after adding it.
    undo.push(f"remove the worktree {path}", lambda: _remove_worktree_if_there(here.git, path))
    here.git.add_worktree(path, plan.branch)
    commit = _scaffold_at_the_branch_point(path, plan, undo)
    return _started(plan, commit, path, f"start the harness in {path} — branch '{plan.branch}' is checked "
                                        f"out there, and this checkout did not move.")


def _create_branch(git: ArcGit, plan: _StartPlan, undo: "_Undo") -> None:
    git.create_branch(plan.branch, plan.point.commit)
    undo.push(f"delete the branch {plan.branch}", lambda: _delete_if_unmoved(git, plan.branch, plan.point.commit))


def _scaffold_at_the_branch_point(root: Path, plan: _StartPlan, undo: "_Undo") -> str:
    """In the new checkout at ``root``: its own register, the checks again, the scaffold, the commit."""
    there = _branch_point_checkout(root, plan.point)
    _check_new(there, plan.key, plan.name)
    meta = ArcMeta(key=plan.key, status="open", branch=plan.branch, created=plan.today(), title=plan.title,
                   last_handoff_head=there.git.head())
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
                   worktree=str(worktree) if worktree else None, next=next_step)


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


def _refuse_a_shared_root(project: Path) -> None:
    """A tracking root set by the environment or git config is ONE absolute path for every worktree
    of the clone (ARC-D9): the new worktree's arc would be written to this checkout's folder."""
    source = _configured_root(project)
    if source:
        raise RootError(
            f"the tracking root is set by {source} — one absolute path, and every worktree of this clone "
            f"shares it, so the new worktree's arc would be written into this checkout's folder. "
            f"--worktree needs the in-repo default root (<worktree>/.claude); an external tracking folder "
            f"is session-arcs build Phase 3.")


def _configured_root(project: Path) -> str:
    if os.environ.get(ENV_VAR, "").strip():
        return f"${ENV_VAR}"
    if (read_git_config_root(project) or "").strip():
        return f"git config {GIT_CONFIG_KEY}"
    return ""


# ---- adopt --------------------------------------------------------------------------------------

def adopt(project: Path, name: str, key: str, *, title: Optional[str] = None,
          today: Callable[[], date] = date.today) -> Outcome:
    """The current branch becomes a new arc; nothing moves — see the module doc."""
    here = open_checkout(project)
    branch = _require_a_branch(here.git, "adopt")
    _refuse_an_unborn_branch(here.git, "adopt")
    _check_new(here, key, name)
    _refuse_an_open_arc_bound_here(here, branch)
    warnings = _default_branch_warnings(here.git, branch, name)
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
    here = open_checkout(project)
    arc_file = _arc_file_of(here, name)
    branch = _require_a_branch(here.git, "bind")
    _require_committed_here(here, name, arc_file, branch)
    _require_unchanged(here.git, arc_file)
    meta = _readable(arc_file)
    _refuse_closed(meta, name, arc_file)
    if meta.branch == branch:
        return Outcome("unchanged", name, meta.key, branch,
                       reason=f"arc '{name}' is already bound to branch '{branch}' — nothing to do.")
    _refuse_an_open_arc_bound_here(here, branch)
    _refuse_an_unmerged_branch(here.git, name, meta.branch, branch)
    _refuse_binding_an_arc_moved_on_elsewhere(here.git, name, meta, arc_file)
    message = f"{SUBJECT_PREFIX}bind {name} ({meta.key}) to {branch}"
    return _transaction(lambda undo: Outcome(
        "committed", name, meta.key, branch, _commit_rewrite(here, arc_file, replace(meta, branch=branch),
                                                             message, undo),
        next=f"hand off with `st-handoff --payload <file> --arc {name}`."))


def _arc_file_of(here: Checkout, name: str) -> Path:
    try:
        return here.arc_file(name)
    except RegistryError as exc:
        raise ArcCommandRefusal(f"{exc} — bind takes the arc's FOLDER name.") from exc


def _require_committed_here(here: Checkout, name: str, arc_file: Path, branch: str) -> None:
    if here.git.is_committed(arc_file):
        return
    places = [where for folder in scan_arcs(here.git, here.arcs_folder).folders if folder.name == name
              for where in folder.where if where != WORKING_TREE]
    found = f"it is on {', '.join(places)}" if places else "no branch this clone has holds it"
    raise ArcCommandRefusal(
        f"arc '{name}' is not committed on branch '{branch}' ({arc_file} is not in HEAD) — {found}. Merge "
        f"the branch that holds it into '{branch}', then bind. ({NOT_FETCHED}.)")


def _require_unchanged(git: ArcGit, arc_file: Path) -> None:
    if not git.is_clean([arc_file]):
        raise CheckoutRefusal(f"{arc_file} has uncommitted changes — bind rewrites it and commits it alone. "
                              f"Commit or discard them first.")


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


def _refuse_an_unmerged_branch(git: ArcGit, name: str, old: str, branch: str) -> None:
    """The branch the arc records — local, or a remote-tracking copy — holds commits HEAD lacks: two
    branches could then mint the arc's next entry numbers."""
    ahead = [(ref, git.count_missing(ref)) for ref in git.branch_refs() if _names_branch(ref, old)]
    ahead = [(ref, count) for ref, count in ahead if count]
    if ahead:
        held = ", ".join(f"{ref}: {count}" for ref, count in ahead)
        raise ArcCommandRefusal(
            f"the branch arc '{name}' is bound to, '{old}', holds commits this branch lacks ({held}) — "
            f"bound here now, two branches could mint the arc's next entry numbers. Merge it into "
            f"'{branch}' first (or delete it, if its work landed another way, such as a squash), then "
            f"bind. ({NOT_FETCHED}.)")


def _refuse_binding_an_arc_moved_on_elsewhere(git: ArcGit, name: str, meta: ArcMeta, arc_file: Path) -> None:
    """AB-D23's check, for ``bind`` (T-154 (a)): another ref bound or closed the arc in a commit this
    branch lacks, so this checkout's record — the one ``bind`` would rewrite — is not the arc's latest."""
    news = elsewhere.news_elsewhere(git, arc_file, meta)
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


@dataclass(frozen=True)
class _ClosePlan:
    """Everything close writes, computed and proved before anything is: ``{path: new text}`` for each
    task file it changes, and what it moves."""

    texts: Dict[Path, str]
    moved: Tuple[str, ...]
    destination: Optional[Tuple[str, str]]


def close(project: Path, name: str) -> Closed:
    """Close arc ``name`` on its bound branch — see the module doc."""
    here = open_checkout(project)
    arc_file = _arc_file_to_close(here, name)
    branch = _branch_to_close_on(here.git)
    _require_the_arc_here(here, name, arc_file, branch)
    meta = _readable_to_close(arc_file)
    _refuse_closing_twice(meta, name, arc_file)
    _refuse_another_branch(meta, name, branch)
    _require_clean_to_close(here.git, [arc_file])
    _refuse_closing_an_arc_moved_on_elsewhere(here.git, name, meta, arc_file)
    own = instantiate(here.register, name)
    plan = _close_plan(here, own, arc_file)
    regions = closing.arc_regions(own, lambda rel: _text_to_commit(here.roots.tracking / rel, plan.texts))
    message = f"{SUBJECT_PREFIX}close {name} ({meta.key})"
    commit = _transaction(lambda undo: _commit_close(here, plan, arc_file, replace(meta, status="closed"),
                                                     message, undo))
    return Closed(name, meta.key, branch, commit, plan.moved, tuple(closing.task_ids(plan.moved)),
                  plan.destination, tuple(regions))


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
    if here.git.is_committed(arc_file):
        return
    places = [where for folder in scan_arcs(here.git, here.arcs_folder).folders if folder.name == name
              for where in folder.where if where != WORKING_TREE]
    found = f"it is on {', '.join(places)}" if places else "no branch this clone has holds it"
    raise ArcCommandRefusal(
        f"arc '{name}' is not on branch '{branch}' ({arc_file} is not in HEAD) — {found}. close runs on the "
        f"arc's bound branch, which holds its folder: check that branch out, then close. ({NOT_FETCHED}.)")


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


def _refuse_another_branch(meta: ArcMeta, name: str, branch: str) -> None:
    if meta.branch != branch:
        raise ArcCommandRefusal(
            f"arc '{name}' is bound to branch '{meta.branch}', not '{branch}' — close runs on the arc's "
            f"bound branch, where its tasks and entries are current. Check out '{meta.branch}' and close "
            f"there; or, if that branch was merged here and the arc lives on here, move it first with "
            f"`st-arc bind {name}`, then close.")


def _refuse_closing_an_arc_moved_on_elsewhere(git: ArcGit, name: str, meta: ArcMeta, arc_file: Path) -> None:
    """AB-D23's check, for ``close`` (T-154 (a)): this checkout's record says open and bound here, and
    another ref bound or closed the arc in a commit this branch lacks. Asked BEFORE the plan: the plan
    would be made from task files the arc has left."""
    news = elsewhere.news_elsewhere(git, arc_file, meta)
    if news:
        raise ArcCommandRefusal(
            f"arc '{name}' has moved on elsewhere: {elsewhere.says(news)} — a change this branch's "
            f"history lacks. Closing here would move tasks from files the arc has left, and the merge "
            f"back would conflict. Merge `{elsewhere.short(news[0][0])}` into this branch first: the "
            f"arc is then closed here too, or bound to the branch to close it on. {elsewhere.leftover(news)} "
            f"({NOT_FETCHED}.)")


def _close_plan(here: Checkout, own: Register, arc_file: Path) -> _ClosePlan:
    """The task files' new texts, refused and proved before anything is written."""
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
    shared = _shared_task_file(here, spec, role)
    _require_clean_to_close(here.git, [arc_tasks, shared])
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


def _shared_task_file(here: Checkout, spec: Mapping, role: str) -> Path:
    path = here.roots.tracking / spec["file"]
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
    undo.push(f"restore {', '.join(map(str, written))}", lambda: here.git.restore_head(written))
    for path, text in plan.texts.items():
        fileio.write_text(path, text)
    write_arc(arc_file, meta)
    here.git.stage(written)
    here.git.commit_paths(message, written)
    return here.git.head()


# ---- what the commands share ----------------------------------------------------------------------

def _check_new(checkout: Checkout, key: str, name: str) -> None:
    check_new_arc(key, name, register=checkout.register, tracking_root=checkout.roots.tracking,
                  store=checkout.git, project=checkout.git)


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
    undo.push("unstage the new files", lambda: checkout.git.unstage_new(paths))
    checkout.git.stage(paths)
    checkout.git.commit_paths(message, paths)
    return checkout.git.head()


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
    undo.push(f"restore {path}", lambda: checkout.git.restore_head([path]))
    write_arc(path, meta)
    checkout.git.stage([path])
    checkout.git.commit_paths(message, [path])
    return checkout.git.head()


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
