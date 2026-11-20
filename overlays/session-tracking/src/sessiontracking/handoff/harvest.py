"""Harvest — the in-process port of ``handoff-harvest.sh`` (session-arcs step 0.3), as ``st-harvest``.

Prints the subjects of the commits a handoff should credit, newest first, one per line, so the
session-handoff skill can seed "what was done".

**Boundary** — the newest commit, in ``git log``'s default date order walking ALL parents, whose
SUBJECT starts with ``HANDOFF_PREFIX``. Walking second parents is load-bearing: in the ``71c1fa0``
shape the previous handoff is reachable only through a merge's second parent, so a first-parent
boundary search finds nothing and silently falls back (mutation H3). Matching the SUBJECT only is
AB-D8: the bash's ``--grep`` also matched body lines, so a commit quoting a handoff became the
boundary.

**Listing** — ``--first-parent --no-merges`` (AB-D1), after a boundary AND in the fallback (AB-D9):
a merge, and everything a merge brought in, is not this line of work's.

**Fallback** — no boundary: ``FALLBACK_NOTE`` on stderr, then the last ``FALLBACK_COUNT`` commits.

Behaviour is pinned by ``tests/test_harvest_golden.py``, which runs the SAME goldens against the bash
and this port; where AB-D1/AB-D8/AB-D9 changed the answer, the golden expects the port's output and
the bash variant is a strict xfail.

Windows-safe by construction (ARC-D17): git runs as an argument list (no shell), its output is
decoded as UTF-8 explicitly, and the command WRITES UTF-8 (``sessiontracking.console``) — a piped
stdout on native Windows would otherwise use the ANSI code page, which has no ``→``.
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path
from typing import List, Optional, Sequence, TextIO

from sessiontracking.console import use_utf8_output

HANDOFF_PREFIX = "chore(session-handoff): session "
FALLBACK_COUNT = 20
FALLBACK_NOTE = (
    "handoff-harvest: no 'chore(session-handoff): session ' commit found; "
    "falling back to last 20 commits"
)
LIST_FLAGS = ("--first-parent", "--no-merges")


class GitError(Exception):
    """A git command exited nonzero. ``returncode`` and ``stderr`` are git's own."""

    def __init__(self, returncode: int, stderr: str):
        super().__init__(stderr)
        self.returncode = returncode
        self.stderr = stderr


def run_git(repo_root: Path, *args: str) -> str:
    """Run ``git <args>`` with ``cwd=repo_root`` and return its stdout.

    Uses ``subprocess.run`` with an argument list (never ``shell=True``), ``capture_output=True`` and
    ``encoding="utf-8"``. A nonzero exit raises ``GitError(returncode, stderr)``.
    """
    result = subprocess.run(
        ["git", *args],
        cwd=repo_root,
        capture_output=True,
        encoding="utf-8",
    )
    if result.returncode != 0:
        raise GitError(result.returncode, result.stderr)
    return result.stdout


def find_boundary(repo_root: Path) -> Optional[str]:
    """The SHA of the newest handoff commit, or ``None`` when there is none.

    Runs ``git log --format=%H%x1f%s --grep=^chore(session-handoff): session `` — the ``--grep``
    only PRE-FILTERS candidates (it also matches body lines) — and returns the SHA of the FIRST
    output line whose subject (the text after the ``\\x1f``) starts with ``HANDOFF_PREFIX``.
    No ``--first-parent`` here: the search must walk second parents. A ``GitError`` (for example a
    repository with no commits yet) also means ``None``, as the bash's ``|| true`` did.
    """
    try:
        output = run_git(repo_root, "log", "--format=%H%x1f%s", "--grep=^chore(session-handoff): session ")
    except GitError:
        return None
    for line in output.splitlines():
        sha, _, subject = line.partition("\x1f")
        if subject.startswith(HANDOFF_PREFIX):
            return sha
    return None


def list_subjects(repo_root: Path, boundary: Optional[str]) -> List[str]:
    """The subjects to credit, newest first, without their newlines.

    - ``boundary`` given: ``git log --first-parent --no-merges --format=%s <boundary>..HEAD``.
    - ``boundary`` is ``None``: ``git log -n 20 --first-parent --no-merges --format=%s``.
    An empty range gives ``[]``. A ``GitError`` propagates.
    """
    if boundary:
        args = [*LIST_FLAGS, "--format=%s", f"{boundary}..HEAD"]
    else:
        args = [*LIST_FLAGS, "--format=%s", "-n", str(FALLBACK_COUNT)]
    return run_git(repo_root, "log", *args).splitlines()


def main(
    argv: Optional[Sequence[str]] = None,
    *,
    out: TextIO = sys.stdout,
    err: TextIO = sys.stderr,
) -> int:
    """``st-harvest [--repo-root PATH]`` — returns the exit code.

    ``--repo-root`` defaults to the current directory (git finds the repository from any folder
    inside it). ``argv`` of ``None`` means ``sys.argv[1:]``. Then:
    1. ``boundary = find_boundary(repo_root)``; when it is ``None``, print ``FALLBACK_NOTE`` to
       ``err``.
    2. Print each subject from ``list_subjects(repo_root, boundary)`` to ``out``, one per line.
    3. Return 0. If ``list_subjects`` raises ``GitError``, write its ``stderr`` to ``err`` and return
       its ``returncode``.
    """
    use_utf8_output()
    parser = argparse.ArgumentParser(description="Harvest commits for session handoff")
    parser.add_argument("--repo-root", type=Path, default=".")
    args = parser.parse_args(argv)

    repo_root = args.repo_root.resolve()

    boundary = find_boundary(repo_root)
    if boundary is None:
        print(FALLBACK_NOTE, file=err)
    try:
        subjects = list_subjects(repo_root, boundary)
    except GitError as exc:
        err.write(exc.stderr)
        return exc.returncode
    for subject in subjects:
        print(subject, file=out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
