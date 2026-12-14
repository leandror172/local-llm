"""Whose git data is a folder's? — the two structural questions that tell a tracking store's OWN git data
from another repository's (session-arcs step 3.1 round 2, extracted in step 3.4 round 2; ARC-D16, AB-D25).

A store made by ``st-tracking init --external`` holds a ``.git`` pointer file to git data that is ITS OWN:
its git dir IS its common dir, and the data names no work tree (``core.worktree`` unset, so the folder can
move). Two look-alikes pass ``layout.classify_folder`` as a store and are not one:

- a LINKED WORK TREE of another repository — its ``.git`` is a gitdir file too, but it names
  ``<repo>/.git/worktrees/<name>``: git dir ≠ common dir (``linked_work_tree``);
- a checkout whose git data sets ``core.worktree`` — a submodule, or a repository set up by hand
  (``work_tree_of_its_own``).

Two callers ask these questions and word their own refusals (extract the mechanism, keep the divergence):
``init`` (adopting a folder) and ``usable.check_usable_store`` (a pointer that may have been set by hand —
a handoff would otherwise commit tracking files into that other repository). Detection only: nothing here
refuses, writes, or raises on git's answers.
"""

from __future__ import annotations

import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from sessiontracking.gitenv import git_environment
from sessiontracking.roots import path_git_printed


@dataclass(frozen=True)
class LinkedWorkTree:
    """A folder that is a linked work tree: its own git dir, and the repository's common dir it belongs to."""
    git_dir: Path
    common_dir: Path


def _ask_git(folder: Path, *args: str) -> subprocess.CompletedProcess:
    """Run a git QUESTION in ``folder``; its exit code is part of the answer, so it never raises on it."""
    return subprocess.run(["git", *args], cwd=folder, capture_output=True, encoding="utf-8",
                          env=git_environment())


def linked_work_tree(folder: Path) -> Optional[LinkedWorkTree]:
    """``folder``'s git dir and common dir when they differ — a linked work tree; ``None`` when they
    are one (a repository's own git data), or when git cannot answer."""
    git_dir = _resolved_dir(folder, "--git-dir")
    common_dir = _resolved_dir(folder, "--git-common-dir")
    if git_dir is None or common_dir is None or git_dir == common_dir:
        return None
    return LinkedWorkTree(git_dir=git_dir, common_dir=common_dir)


def _resolved_dir(folder: Path, flag: str) -> Optional[Path]:
    """git's answer to ``rev-parse <flag>`` in ``folder``, read against it and resolved (git answers
    ``.git`` from a main checkout, an absolute path from a linked one); ``None`` when git cannot answer."""
    answer = _ask_git(folder, "rev-parse", flag)
    return (folder / path_git_printed(answer.stdout)).resolve() if answer.returncode == 0 else None


def work_tree_of_its_own(folder: Path) -> Optional[str]:
    """The ``core.worktree`` value ``folder``'s git data sets, stripped; ``None`` when it sets none (or
    git cannot answer)."""
    answer = _ask_git(folder, "config", "--get", "core.worktree")
    if answer.returncode != 0:
        return None
    value = answer.stdout.strip()
    return value if value else None
