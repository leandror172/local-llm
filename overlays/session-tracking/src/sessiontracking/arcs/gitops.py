"""The git steps ``st-arc`` takes beyond what a handoff takes (session-arcs step 1.8; ARC-D11, AB-D22).

``ArcGit`` is ``handoff.gitio.SubprocessGit`` plus branch, worktree and commit steps. It is a
subclass in ``arcs/`` on purpose: the handoff never creates a branch (ARC-D14), so its adapter does
not offer to. Paths are handed in ABSOLUTE, as to every adapter of the store seam.

Each writing step is one git command with one undo, so a transaction can unwind exactly what it
made: ``create_branch`` / ``delete_branch``, ``switch`` / ``switch_detached``, ``add_worktree`` /
``remove_worktree``. ``commit_paths`` commits ONLY the paths it names (``git commit -- <paths>``):
whatever else is staged stays staged and out of the commit. A failed git command raises
``GitStepError``, whose message carries git's own stderr — a rejecting hook says why.
"""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Iterable, List, Optional

from sessiontracking.gitenv import git_environment
from sessiontracking.handoff.gitio import SubprocessGit


class GitStepError(Exception):
    """A git command ``st-arc`` ran failed; the message is the command and git's stderr."""


class ArcGit(SubprocessGit):
    """``SubprocessGit`` and the steps that start, adopt and bind an arc."""

    def _step(self, args: List[str]) -> str:
        """Run ``git <args>`` here; its stdout, or ``GitStepError`` naming git's stderr."""
        done = subprocess.run(["git", *args], cwd=self.repo_root, capture_output=True, encoding="utf-8",
                              env=git_environment())
        if done.returncode != 0:
            said = (done.stderr or done.stdout).strip() or f"exit status {done.returncode}"
            raise GitStepError(f"`git {' '.join(args)}` failed: {said}")
        return done.stdout

    def _answers(self, args: List[str]) -> subprocess.CompletedProcess:
        """Run a git QUESTION whose exit code is part of the answer; never raises on it."""
        return subprocess.run(["git", *args], cwd=self.repo_root, capture_output=True, encoding="utf-8",
                              env=git_environment())

    # ---- questions ---------------------------------------------------------------------------

    def commit_of(self, rev: str) -> Optional[str]:
        """The full id of the commit ``rev`` names here, or ``None`` when it names none."""
        done = self._answers(["rev-parse", "--verify", "--quiet", "--end-of-options", f"{rev}^{{commit}}"])
        return done.stdout.strip() if done.returncode == 0 else None

    def remote_default_ref(self, remote: str = "origin") -> Optional[str]:
        """The ref ``refs/remotes/<remote>/HEAD`` points at (``refs/remotes/origin/main``), or ``None``
        when it is not set — it is set by a clone, or by ``git remote set-head``; never fetched here."""
        done = self._answers(["symbolic-ref", "--quiet", f"refs/remotes/{remote}/HEAD"])
        return done.stdout.strip() if done.returncode == 0 else None

    def is_branch_name(self, name: str) -> bool:
        """Whether git would take ``name`` as a new branch's name. ``--branch`` refuses what no branch
        may be called (a leading ``-``), but takes ``@{-1}`` — the PREVIOUS branch's name, which is not
        a name of its own — so the full ref is checked too."""
        return self._answers(["check-ref-format", "--branch", name]).returncode == 0 \
            and self._answers(["check-ref-format", f"refs/heads/{name}"]).returncode == 0

    def count_missing(self, ref: str, *, from_: str = "HEAD") -> int:
        """How many commits ``ref`` holds that ``from_`` lacks."""
        return int(self._step(["rev-list", "--count", f"{from_}..{ref}", "--"]).strip())

    def tracked_changes(self) -> List[str]:
        """``git status --porcelain`` without untracked files: every staged or unstaged change to a
        tracked file."""
        return [line for line in self._step(["status", "--porcelain", "--untracked-files=no"]).split("\n") if line]

    def is_committed(self, path) -> bool:
        """Whether the ABSOLUTE ``path`` is a file in HEAD's tree."""
        found = self.objects_on_refs([("HEAD", path)])[0]
        return found is not None and found[1][1] == "blob"

    # ---- steps, each with its undo -----------------------------------------------------------

    def create_branch(self, name: str, start: str) -> None:
        """A new local branch at commit ``start``, tracking nothing: an arc's branch is not the
        branch it started from (``branch --track`` would make ``git push`` aim at that one)."""
        self._step(["branch", "--no-track", "--end-of-options", name, start])

    def delete_branch(self, name: str) -> None:
        self._step(["branch", "-D", "--end-of-options", name])

    def switch(self, branch: str) -> None:
        """Move this checkout to ``branch``. What git's index held is forgotten FIRST (``forget_the_index``; T-194)
        — a failing post-checkout hook makes a switch that happened exit 1 — so the next path is spelled as the
        index arrived at holds it."""
        self.forget_the_index()
        self._step(["switch", "-q", "--no-guess", branch])

    def switch_detached(self, commit: str) -> None:
        """``switch``, to a commit and no branch; the index is forgotten the same way."""
        self.forget_the_index()
        self._step(["switch", "-q", "--detach", commit])

    def add_worktree(self, path: Path, branch: str) -> None:
        self._step(["worktree", "add", "-q", str(path), branch])

    def remove_worktree(self, path: Path) -> None:
        """Remove the worktree at ``path`` and its folder — ``--force``: what is left in it is the
        failed transaction's, already undone."""
        self._step(["worktree", "remove", "--force", str(path)])

    def stage(self, paths: Iterable) -> None:
        self._step(self._pathspec_call(["add"], paths))

    def unstage_new(self, paths: Iterable) -> None:
        """Take NEW files out of the index again — the exact inverse of ``stage`` for a path HEAD
        lacks, and harmless for one never staged (``--ignore-unmatch``). Their files stay on disk."""
        self._step(self._pathspec_call(["rm", "-q", "--cached", "--ignore-unmatch"], paths))

    def commit_paths(self, message: str, paths: Iterable) -> None:
        """Commit the ABSOLUTE ``paths``, already staged, and nothing else that is staged."""
        self._step(self._pathspec_call(["commit", "-q", "-m", message], paths))
