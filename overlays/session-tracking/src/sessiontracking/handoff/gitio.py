# gitio.py
#
# Tiny git adapter for the handoff orchestrator. Injected so the orchestration
# logic can be unit-tested with a fake, while production uses real git. All
# methods run with cwd = repo_root.
#
# The store seam (session-arcs step 0.6; ARC-D2, ARC-D16): callers hand in ABSOLUTE
# paths, and this adapter alone turns each into a pathspec relative to its own root.
# Where git runs is therefore independent of where the register's paths resolve and
# of the project: the v1 layout, a tracking root inside the project, and Phase 3's
# external store (this class pointed at the tracking folder) all use this one class.

import subprocess
from pathlib import Path
from typing import Iterable, List, Optional


class StoreError(Exception):
    """A path handed to the adapter is relative, or lies outside the adapter's repository."""


class SubprocessGit:
    """Real-git implementation of the adapter the orchestrator depends on."""

    def __init__(self, repo_root):
        self.repo_root = str(repo_root)

    def _run(self, args: List[str]) -> subprocess.CompletedProcess:
        return subprocess.run(
            ["git", *args],
            cwd=self.repo_root,
            capture_output=True,
            encoding="utf-8",  # git's output is UTF-8; never the platform default (ARC-D17)
            check=True,
        )

    def _pathspecs(self, paths: Iterable) -> List[str]:
        """Each absolute path as a pathspec relative to this repository's root.

        Both sides are resolved, so a path reached through a symlink still roots correctly
        (``~/workspaces`` -> ``/mnt/i/workspaces`` on the dev machine). A relative path is
        refused, never guessed at: read against the wrong root, git reports a missing file as
        clean, and the precondition passes vacuously.
        """
        root = Path(self.repo_root).resolve()
        specs = []
        for path in map(Path, paths):
            if not path.is_absolute():
                raise StoreError(f"{path} is a relative path; the store at {root} takes absolute paths only")
            try:
                specs.append(path.resolve().relative_to(root).as_posix())
            except ValueError:
                raise StoreError(f"{path} is outside the store at {root}") from None
        return specs

    def is_clean(self, paths: Iterable) -> bool:
        """True if none of the given absolute paths have uncommitted changes."""
        result = self._run(["status", "--porcelain", "--", *self._pathspecs(paths)])
        return result.stdout.strip() == ""

    def add(self, paths: Iterable) -> None:
        self._run(["add", "--", *self._pathspecs(paths)])

    def commit(self, message: str) -> None:
        self._run(["commit", "-m", message])

    def restore_head(self, paths: Iterable) -> None:
        """Reset the given absolute paths to HEAD, index AND work tree (the rollback primitive).

        ``--no-overlay`` also removes a file HEAD lacks — a staged new archive file. Restoring
        from HEAD, not the index, is AB-D12: the handoff stages its own edits before it commits,
        so a plain ``checkout --`` "restored" the new content after a failed commit. Every path
        must be known to git (in HEAD or the index), or git aborts the whole restore.
        """
        self._run(["checkout", "--no-overlay", "HEAD", "--", *self._pathspecs(paths)])

    def current_branch(self) -> Optional[str]:
        """The branch this checkout is on, or ``None`` on a detached HEAD (session-arcs step 1.5).

        The SYMBOLIC ref, not ``rev-parse --abbrev-ref HEAD`` — that answers the string "HEAD" when
        detached, which a caller must then tell apart from a name. A branch with no commit yet is
        still a branch. Each linked worktree answers for itself. Ask the adapter rooted at the
        PROJECT: an arc binds a project branch, whatever repository the tracking files live in.
        """
        result = subprocess.run(
            ["git", "symbolic-ref", "--quiet", "--short", "HEAD"],
            cwd=self.repo_root, capture_output=True, encoding="utf-8",
        )
        if result.returncode == 1:  # --quiet: "HEAD is not a symbolic ref" — detached
            return None
        result.check_returncode()
        return result.stdout.strip()

    def head(self) -> Optional[str]:
        """The commit HEAD names, as a full id; ``None`` on a branch with no commit yet."""
        result = subprocess.run(
            ["git", "rev-parse", "--verify", "--quiet", "HEAD^{commit}"],
            cwd=self.repo_root, capture_output=True, encoding="utf-8",
        )
        return result.stdout.strip() if result.returncode == 0 else None

    def subject_of_run(self, trailer: str, handle: str) -> Optional[str]:
        """The subject of the commit reachable from HEAD whose ``trailer`` is exactly ``handle``;
        ``None`` when there is none (session-arcs step 1.6: a handoff commit carries its run's
        handle, so a promote re-run after a crash finds its own commit).

        ``--grep`` only PRE-FILTERS: it also matches a body line that merely quotes the trailer
        (AB-D8's shape). The answer comes from git's trailer parser.
        """
        result = subprocess.run(
            ["git", "log", "--fixed-strings", f"--grep={trailer}: {handle}",
             f"--format=%s%x1f%(trailers:key={trailer},valueonly,separator=%x1e)%x1d"],
            cwd=self.repo_root, capture_output=True, encoding="utf-8",
        )
        if result.returncode != 0:  # no commit yet: nothing to find
            return None
        for record in result.stdout.split("\x1d"):
            subject, _, values = record.strip("\n").partition("\x1f")
            if handle in (value.strip() for value in values.split("\x1e")):
                return subject
        return None

    def status_short(self) -> str:
        return self._run(["status", "--porcelain"]).stdout

    def log_messages(self, n: int = 5) -> List[str]:
        """Return the subject lines of the last n commits."""
        result = self._run(["log", f"--format=%s", f"-{n}"])
        return result.stdout.strip().splitlines()
