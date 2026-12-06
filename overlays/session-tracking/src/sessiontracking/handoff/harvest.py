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

**With ``--arc NAME``** (step 1.6; ARC-D2, AB-D19 (5)) the boundary is the arc's own record:
``last_handoff_head`` in its ``arc.yaml``, the commit its last handoff was made ON TOP OF. The range
``<sha>..HEAD`` therefore holds that handoff's commit, which is dropped for touching ONLY the
tracking root — never for its subject, so commit wording is free to change. It also fixes what
AB-D1 left alone: a newer FOREIGN handoff arriving through a merge is no longer the boundary. The
record is used only when it is an ancestor of HEAD — ``git log <sha>..HEAD`` does not fail on a
commit a rebase left behind, it credits the whole branch again — and otherwise harvest says so and
falls back to the legacy boundary above. This path reads the register: the arc's folder is where
its ``layout:`` puts it.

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

from sessiontracking.arc import ArcError, load_arc
from sessiontracking.console import use_utf8_output
from sessiontracking.register import RegistryError, arc_metadata_file, load_register
from sessiontracking.roots import RootError, check_v1_register_fits, resolve_roots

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


# ---- an arc's own boundary (step 1.6) ------------------------------------------------------------

def recorded_boundary(repo_root: Path, arc: str) -> Optional[str]:
    """``last_handoff_head`` of the arc in folder ``arc``, or ``None`` when it records none. Raises
    ``RegistryError`` / ``RootError`` / ``ArcError`` when the arc cannot be found."""
    roots = resolve_roots(repo_root)
    register = load_register(roots.registry, schemas=(1, 2))
    check_v1_register_fits(roots, register)
    return load_arc(roots.tracking / arc_metadata_file(register, arc)).last_handoff_head


def is_ancestor(repo_root: Path, sha: str) -> bool:
    """Whether ``sha`` is an ancestor of HEAD. A commit this clone does not have is not."""
    done = subprocess.run(["git", "merge-base", "--is-ancestor", sha, "HEAD"],
                          cwd=repo_root, capture_output=True, encoding="utf-8")
    return done.returncode == 0


def work_tree_top(folder: Path) -> Path:
    """The top of the git work tree ``folder`` is in. Raises ``GitError`` outside any."""
    return Path(run_git(folder, "rev-parse", "--show-toplevel").strip())


def tracking_prefix(project: Path) -> Optional[str]:
    """The tracking root as git names paths — relative to the work tree's top, ``/``-terminated —
    or ``None`` when it lies outside the repository (then no commit of this history can touch it)."""
    try:
        return (resolve_roots(project).tracking.resolve()
                .relative_to(work_tree_top(project).resolve()).as_posix() + "/")
    except ValueError:
        return None


def list_since(repo_root: Path, sha: str, prefix: Optional[str]) -> List[str]:
    """The subjects of ``<sha>..HEAD`` — first parents, no merges, newest first — without the
    commits whose every changed file is under ``prefix``. A commit that changes no file is kept: it
    does not touch ONLY the tracking root."""
    output = run_git(repo_root, "-c", "core.quotePath=false", "log", *LIST_FLAGS,
                     "--name-only", "--format=%x1e%s%x1f", f"{sha}..HEAD")
    subjects = []
    for record in output.split("\x1e")[1:]:
        subject, _, names = record.partition("\x1f")
        files = [name for name in names.splitlines() if name]
        if prefix and files and all(name.startswith(prefix) for name in files):
            continue
        subjects.append(subject)
    return subjects


def _harvest_arc(project: Path, arc: str, out: TextIO, err: TextIO) -> Optional[int]:
    """Print the arc's harvest and return 0; return 2 when the arc cannot be found; return ``None``
    — after a note on ``err`` — when its record cannot be used and the legacy boundary must be.
    ``project`` is the PROJECT root: the register and the tracking root are looked up from it."""
    repo_root = project
    try:
        sha = recorded_boundary(project, arc)
    except (RegistryError, RootError, ArcError) as exc:
        print(f"st-harvest: {exc}", file=err)
        return 2
    if sha is None:
        print(f"st-harvest: arc '{arc}' records no handoff yet (no last_handoff_head); using the "
              f"newest handoff commit by subject instead", file=err)
        return None
    if not is_ancestor(repo_root, sha):
        print(f"st-harvest: arc '{arc}' records its last handoff on top of {sha}, which is not an "
              f"ancestor of HEAD (a rebase or a squash, or another clone's commit); using the newest "
              f"handoff commit by subject instead", file=err)
        return None
    for subject in list_since(repo_root, sha, tracking_prefix(repo_root)):
        print(subject, file=out)
    return 0


def main(
    argv: Optional[Sequence[str]] = None,
    *,
    out: TextIO = sys.stdout,
    err: TextIO = sys.stderr,
) -> int:
    """``st-harvest [--repo-root PATH] [--arc NAME]`` — returns the exit code.

    ``--arc`` (the arc's folder name) harvests from the arc's recorded boundary — see the module
    doc — and falls through to the steps below, with a note, when that record cannot be used.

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
    parser.add_argument("--repo-root", type=Path, default=None)
    parser.add_argument("--arc", default=None, metavar="NAME")
    args = parser.parse_args(argv)

    repo_root = (args.repo_root or Path(".")).resolve()

    if args.arc is not None:
        # The arc's files hang off the PROJECT root. Given no --repo-root that is the work tree's
        # top, as for st-handoff — not the folder the command happens to run in, where the register
        # would be looked for under a subfolder and reported missing.
        try:
            project = repo_root if args.repo_root else work_tree_top(repo_root)
        except GitError as exc:
            print(f"st-harvest: {exc.stderr.strip() or 'not inside a git repository'}", file=err)
            return 2
        done = _harvest_arc(project, args.arc, out, err)
        if done is not None:
            return done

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
