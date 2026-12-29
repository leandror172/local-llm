"""Is the tracking root a store a command may use? (session-arcs step 3.4; ARC-D9, ARC-D16, AB-D25).

Under an EXTERNAL tracking root (``Roots.is_external``) every command that writes there — or reads
its history — first asks ``check_usable_store``. It refuses, in words, before anything is staged or
written:

- the folder lies inside ANOTHER work tree of this clone → that checkout's in-repo root, not a store: run
  the command there, or unset the setting (step 3.4 round 2);
- the folder is not there → the pointer is stale; the refusal names the setting that named it and how
  a moved folder is adopted at its new place (``st-tracking init --external <new path>``);
- its git data is gone → step 3.2's sentence, ``layout.history_missing_message`` (reused, not reworded);
- anything else that is no store (empty, a non-empty folder, a repository with its git data inside, a
  file, a ``.git`` file that is no pointer) → not a tracking store, and how one is made;
- its git data is not its own — a linked work tree of another repository, or git data that sets
  ``core.worktree`` (a pointer set by hand can name one; a handoff would commit there) → refused in its own
  words; the detection is ``ownership``'s, shared with ``init`` (step 3.4 round 2);
- git does not take the store's git data → said, with git's own words;
- the store's HEAD is detached → a commit there would be on no branch, and lost.

An in-repo root is the project's own repository: nothing to check, and the check runs no git.

**The chain is ONE decision, asked in ONE order** (step 3.2): ``store_finding`` asks it and answers with a
``StoreFinding`` — the sentence, and whether the root is ANOTHER work tree's — or ``None``. A writer refuses
with it (``check_usable_store``); a reader (``st-resume``, which only reads) decides what a finding means for
it. Its questions are not safe asked alone — the first refuses the work tree it is asked FROM, the last two
raise on a root that is absent or a file — so no caller asks one of them.

``StoreUnusable`` is a ``RootError``, so every command that reports a ``RootError`` already reports it
(``st-handoff``: exit 2, ``status: "error"``). ``store/`` runs git itself (duplicate before
abstracting: ``init`` has its own two helpers).
"""

from __future__ import annotations

import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from sessiontracking.console import on_one_line
from sessiontracking.gitenv import git_environment
from sessiontracking.roots import RootError, Roots
from sessiontracking.store.init import GitStepFailed, NotARepository, find_clone
from sessiontracking.store.layout import Folder, FolderKind, classify_folder, history_missing_message
from sessiontracking.store.ownership import linked_work_tree, work_tree_of_its_own

#: What a refusal calls the setting when it does not know which one named the root.
UNKNOWN_SOURCE = "the tracking-root setting"


class StoreUnusable(RootError):
    """The external tracking root is not a store a command may use; the message says why and what to do."""


@dataclass(frozen=True)
class StoreFinding:
    """Why an external tracking root is no store a command may use."""
    #: The sentence, exactly as ``check_usable_store`` refuses with it.
    reason: str
    #: The root is ANOTHER work tree's in-repo root (T-185): its files are that checkout's, so a reader
    #: cannot read past this finding.
    in_another_work_tree: bool = False


def store_finding(roots: Roots) -> Optional[StoreFinding]:
    """THE chain, in its one order (see the module doc): ``None`` for an in-repo root — no git is run — and
    for a usable store; otherwise the first question's finding."""
    if not roots.is_external:
        return None
    source = roots.source or UNKNOWN_SOURCE
    another_work_tree = _another_work_tree_reason(roots, source)
    if another_work_tree is not None:
        return StoreFinding(another_work_tree, in_another_work_tree=True)
    reason = (unusable_store_reason(classify_folder(roots.tracking), source=source)
              or _foreign_git_data_reason(roots.tracking, source)
              or _branch_reason(roots.tracking, _symbolic_head(roots.tracking)))
    return None if reason is None else StoreFinding(reason)


def check_usable_store(roots: Roots) -> None:
    """Refuse — ``StoreUnusable``, in the finding's sentence — unless ``roots``' tracking root is in-repo,
    or a store whose git data is there and whose HEAD is on a branch (``store_finding``)."""
    finding = store_finding(roots)
    if finding is not None:
        raise StoreUnusable(finding.reason)


# ---- a root inside ANOTHER work tree of this clone (step 3.4 round 2) ------------------------------------

def _another_work_tree_reason(roots: Roots, source: str) -> Optional[str]:
    """Why a root inside another work tree of this clone is refused; ``None`` when it is in none. Such a
    root reads as external from here, but it is that checkout's in-repo root, not a store."""
    tree = _work_tree_holding(roots.project, roots.tracking)
    return None if tree is None else _build_another_work_tree_reason(roots.tracking, source, tree)


def _work_tree_holding(project: Path, tracking: Path) -> Optional[Path]:
    """The work tree of ``project``'s clone that holds ``tracking`` (``init.find_clone``'s reading of
    ``git worktree list``); ``None`` when none does, or ``project`` is in no clone."""
    try:
        return find_clone(project).work_tree_holding(tracking)
    except (NotARepository, GitStepFailed):
        return None


def _build_another_work_tree_reason(tracking: Path, source: str, tree: Path) -> str:
    return (f"the tracking root {tracking} ({source}) is inside {tree}, another work tree of this repository: a "
            f"configured in-repo root is one absolute path that every work tree shares, so from here it names that "
            f"checkout's files — run the command there, or unset {source} to use this work tree's own default root.")


# ---- git data that is not a store's own (step 3.4 round 2; the detection is ``ownership``'s) -------------

def _foreign_git_data_reason(store: Path, source: str) -> Optional[str]:
    """Why a folder that passes for a store but whose git data is another repository's is refused; ``None``
    when the data is its own. A pointer set by hand can name one: a handoff would commit there."""
    linked = linked_work_tree(store)
    if linked is not None:
        return _build_linked_work_tree_reason(store, source, linked.common_dir)
    value = work_tree_of_its_own(store)
    return None if value is None else _build_own_work_tree_reason(store, source, value)


#: What both foreign-git-data refusals say would go wrong — of ANY command's commit: ``st-arc`` commits there too,
#: and ``st-resume`` prints the sentence after "a handoff would be refused here" (T-175).
A_COMMIT_WOULD_GO_THERE = "a commit of the tracking files would go into that repository. "
#: What both foreign-git-data refusals say the remedy is.
POINT_AT_A_STORE = "Point {source} at a tracking store (`st-tracking init --external <path>` makes one)."


def _build_linked_work_tree_reason(store: Path, source: str, common_dir: Path) -> str:
    return (f"the tracking root {store} ({source}) is a linked work tree of the repository whose git data is at "
            f"{common_dir}, not a tracking store: " + A_COMMIT_WOULD_GO_THERE + POINT_AT_A_STORE.format(source=source))


def _build_own_work_tree_reason(store: Path, source: str, value: str) -> str:
    return (f"the tracking root {store} ({source}): its git data names a work tree of its own (core.worktree = "
            f"{value}) — a repository set up by hand, or a submodule, not a tracking store: "
            + A_COMMIT_WOULD_GO_THERE + POINT_AT_A_STORE.format(source=source))


def unusable_store_reason(folder: Folder, *, source: str) -> Optional[str]:
    """Why ``folder`` — the tracking root ``source`` names — is no usable store; ``None`` for a store
    whose git data is there. Pure: the folder's kind decides the sentence."""
    if folder.kind == FolderKind.STORE:
        return None
    elif folder.kind == FolderKind.ABSENT:
        return _build_stale_pointer_reason(folder.path, source)
    elif folder.kind == FolderKind.STORE_DATA_GONE:
        return history_missing_message(folder.path, folder.pointer.target)
    else:
        return _build_not_a_store_reason(folder.path, source, folder.kind)


def _build_stale_pointer_reason(path: Path, source: str) -> str:
    """Build the refusal sentence for a stale pointer."""
    return (f"the tracking root {path} does not exist — {source} names it, so the pointer is stale. "
            f"If the folder moved, `st-tracking init --external <new path>` adopts it at its new place; "
            f"otherwise point {source} at the store.")


def _build_not_a_store_reason(path: Path, source: str, kind: FolderKind) -> str:
    """Build the refusal sentence for a folder that is not a tracking store: what it is (``FolderKind``'s own
    text), said once."""
    return (f"the tracking root {path} ({source}) cannot be used: it is {kind.value}. "
            f"`st-tracking init --external \"{path}\"` makes a tracking store in an absent or empty folder, "
            f"or adopts an existing one.")


#: ``git symbolic-ref --quiet HEAD``'s exit status on a detached HEAD — and on nothing else.
DETACHED = 1


def _symbolic_head(store: Path) -> subprocess.CompletedProcess:
    """Ask the store's git which branch its HEAD names."""
    return subprocess.run(["git", "symbolic-ref", "--quiet", "HEAD"], cwd=store, capture_output=True,
                          encoding="utf-8", env=git_environment())


def _branch_reason(store: Path, answer: subprocess.CompletedProcess) -> Optional[str]:
    """Why the store, given its git's ``answer`` about HEAD, cannot take a commit; ``None`` when HEAD
    is on a branch. Any failure but ``DETACHED`` is git refusing the git data — said in git's words."""
    if answer.returncode == 0:
        return None
    elif answer.returncode == DETACHED:
        return _build_detached_head_reason(store)
    else:
        return _build_git_refusal_reason(store, answer)


def _build_detached_head_reason(store: Path) -> str:
    """Build the refusal sentence for a detached HEAD. It says what to do first, never "run again": a reader
    (``st-resume``) prints it over a summary that did run."""
    return (f"the tracking store {store} has no branch checked out (a detached HEAD): a commit there would "
            f"be on no branch, and lost. Check out its branch first (`git -C \"{store}\" switch <branch>`).")


def _build_git_refusal_reason(store: Path, answer: subprocess.CompletedProcess) -> str:
    """Build the refusal sentence for git refusing the store's git data — git's own words, folded onto ONE line
    here, where the sentence is made (``console.on_one_line``): git says an unknown extension on two."""
    said = on_one_line(answer.stderr or answer.stdout) or f"exit status {answer.returncode}"
    return f"the tracking store {store} cannot be used: git does not take its git data ({said})."
