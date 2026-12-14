"""Harvest — the in-process port of ``handoff-harvest.sh`` (session-arcs step 0.3), as ``st-harvest``.

Prints the subjects of the commits a handoff should credit, newest first, one per line, so the
session-handoff skill can seed "what was done".

**Boundary** — the newest commit, in ``git log``'s default date order walking ALL parents, whose
SUBJECT starts with ``HANDOFF_PREFIX`` and that is not an AMEND. Walking second parents is
load-bearing: in the ``71c1fa0`` shape the previous handoff is reachable only through a merge's
second parent, so a first-parent boundary search finds nothing and silently falls back (mutation
H3). Matching the SUBJECT only is AB-D8: the bash's ``--grep`` also matched body lines, so a commit
quoting a handoff became the boundary.

**An amend is not the boundary** (AB-D21 (6)): work committed between a handoff and its amend
belongs to the next harvest. An amend's subject is ``… session <handle> — amend`` under both
schemas, and a handoff TITLED "amend" has the very same subject (under schema 2 both carry a
``Handoff-Run`` trailer too). What tells them apart is the handle: a handoff MINTS a new one, an
amend repeats the newest one. So an amend is a handoff-subject commit titled exactly ``amend``
whose handle an OLDER handoff-subject commit of the same walk already carries — read from the
subjects this search already fetched, no further git call. The limit, pinned by a test: when the
handoff an amend names is not in the history (rewritten away, or a ``LATEST`` seeded by migration),
the amend is taken for a handoff and is the boundary, as it always was.

**Listing** — ``--first-parent --no-merges`` (AB-D1), after a boundary AND in the fallback (AB-D9):
a merge, and everything a merge brought in, is not this line of work's. An amend's own commit is
not listed either: it is dropped by the SHA its classification gave, never by re-reading subjects.
Nor is a commit ``st-arc`` made (step 1.8): its subject starts ``ARC_COMMAND_PREFIX``. That is the
legacy listing's only way to know it — it reads no register — and it keeps an adopted arc's first
harvest, which falls back here, from crediting the adopt as work. A schema-1 repository holds no
such commit (``st-arc`` refuses schema 1; measured 0 on every ref of the five repositories,
2026-12-07), so its listings are unchanged.

**Fallback** — no boundary: ``FALLBACK_NOTE`` on stderr, then the last ``FALLBACK_COUNT`` commits.

Behaviour is pinned by ``tests/test_harvest_golden.py``, which runs the SAME goldens against the bash
and this port; where AB-D1/AB-D8/AB-D9 changed the answer, the golden expects the port's output and
the bash variant is a strict xfail.

**With ``--arc NAME``** (step 1.6; ARC-D2, AB-D19 (5)) the boundary is the arc's own record:
``last_handoff_head`` in its ``arc.yaml``, the commit its last handoff was made ON TOP OF. The range
``<sha>..HEAD`` therefore holds that handoff's commit, which is dropped for touching ONLY files a
handoff writes — never for its subject, so commit wording is free to change. Those files are the
register's: a shared role's file, and anything under the layout's ``arcs/`` or ``sessions/`` folders
(AB-D20 (6)). Not the whole tracking root, as first built: at the default root that is ``.claude/``,
which also holds hooks, tools, skills and the index, and a commit that changes only those is work. It also fixes what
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
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, FrozenSet, List, Optional, Sequence, TextIO, Tuple

from sessiontracking.arc import ArcError, load_arc
from sessiontracking.arcs.keys import arc_name_as_its_folder_spells
from sessiontracking.console import use_utf8_output
from sessiontracking.gitenv import git_environment
from sessiontracking.handoff.gitio import SubprocessGit
from sessiontracking.register import (
    Register, RegistryError, arc_metadata_file, load_register, shared_sessions_folder,
)
from sessiontracking.roots import (
    NotInAWorkTree, RootError, Roots, check_v1_register_fits, git_work_tree_top, resolve_roots, work_tree_top,
)

HANDOFF_PREFIX = "chore(session-handoff): session "
#: The title both engines give an amend's commit: ``orchestrator._commit_message`` (schema 1) and
#: ``schema2.AMEND_TITLE``. Kept apart on purpose — the seam tests make each writer's drift fail here.
AMEND_TITLE = "amend"
FALLBACK_COUNT = 20
FALLBACK_NOTE = (
    "handoff-harvest: no 'chore(session-handoff): session ' commit found; "
    "falling back to last 20 commits"
)
LIST_FLAGS = ("--first-parent", "--no-merges")
#: The subject of every commit ``st-arc`` makes (``arcs.lifecycle.SUBJECT_PREFIX``). Scaffolding or
#: binding an arc is not session work, so a legacy listing leaves it out (step 1.8). Kept apart on
#: purpose, as ``AMEND_TITLE`` is: ``test_arc_engine.py`` makes the writer's drift fail here.
ARC_COMMAND_PREFIX = "chore(session-arc): "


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
        env=git_environment(),
    )
    if result.returncode != 0:
        raise GitError(result.returncode, result.stderr)
    return result.stdout


@dataclass(frozen=True)
class SubjectBoundary:
    """The legacy boundary: ``sha`` of the newest handoff commit that is not an amend (``None``: there
    is none, fall back), and the SHAs of every amend — never listed as work."""

    sha: Optional[str]
    amends: FrozenSet[str] = frozenset()


def handoff_commits(repo_root: Path) -> List[Tuple[str, str]]:
    """``(sha, subject)`` of every commit whose SUBJECT starts with ``HANDOFF_PREFIX``, newest first.

    Runs ``git log --format=%H%x1f%s --grep=^chore(session-handoff): session `` — the ``--grep``
    only PRE-FILTERS candidates (it also matches body lines). No ``--first-parent``: the search must
    walk second parents. A ``GitError`` (for example a repository with no commits yet) means none,
    as the bash's ``|| true`` did.
    """
    try:
        output = run_git(repo_root, "log", "--format=%H%x1f%s", "--grep=^chore(session-handoff): session ")
    except GitError:
        return []
    found = []
    for line in output.splitlines():
        sha, _, subject = line.partition("\x1f")
        if subject.startswith(HANDOFF_PREFIX):
            found.append((sha, subject))
    return found


def handle_and_title(subject: str) -> Tuple[str, str]:
    """A handoff subject's handle (``146``, ``P3#1``, ``s143``) and its title, split at the first
    `` — `` — a title may hold more of them, a handle never does."""
    handle, _, title = subject[len(HANDOFF_PREFIX):].partition(" — ")
    return handle, title


def amend_commits(handoffs: Sequence[Tuple[str, str]]) -> FrozenSet[str]:
    """The SHAs of the amends among ``handoffs`` (newest first): titled exactly ``AMEND_TITLE`` AND
    repeating a handle an OLDER one carries. A handoff mints its handle; an amend never does."""
    seen, amends = set(), set()
    for sha, subject in reversed(handoffs):
        handle, title = handle_and_title(subject)
        if title == AMEND_TITLE and handle in seen:
            amends.add(sha)
        seen.add(handle)
    return frozenset(amends)


def find_boundary(repo_root: Path) -> SubjectBoundary:
    """The newest handoff commit that is not an amend, and the amends — see the module doc."""
    handoffs = handoff_commits(repo_root)
    amends = amend_commits(handoffs)
    newest = next((sha for sha, _ in handoffs if sha not in amends), None)
    return SubjectBoundary(newest, amends)


def list_subjects(repo_root: Path, boundary: SubjectBoundary) -> List[str]:
    """The subjects to credit, newest first, without their newlines — the amends left out.

    - ``boundary.sha`` given: ``git log --first-parent --no-merges <sha>..HEAD``.
    - ``boundary.sha`` is ``None``: ``git log -n 20 --first-parent --no-merges``.
    Without the commits ``st-arc`` made. An empty range gives ``[]``. A ``GitError`` propagates.
    """
    if boundary.sha:
        args = [*LIST_FLAGS, "--format=%H%x1f%s", f"{boundary.sha}..HEAD"]
    else:
        args = [*LIST_FLAGS, "--format=%H%x1f%s", "-n", str(FALLBACK_COUNT)]
    listed = (line.partition("\x1f") for line in run_git(repo_root, "log", *args).splitlines())
    return [subject for sha, _, subject in listed
            if sha not in boundary.amends and not subject.startswith(ARC_COMMAND_PREFIX)]


# ---- an arc's own boundary (step 1.6) ------------------------------------------------------------

def recorded_boundary(roots: Roots, register: Register, arc: str) -> Optional[str]:
    """``last_handoff_head`` of the arc in folder ``arc``, or ``None`` when it records none. Raises
    ``RegistryError`` / ``ArcError`` when the arc cannot be found."""
    return load_arc(roots.tracking / arc_metadata_file(register, arc)).last_handoff_head


def is_ancestor(repo_root: Path, sha: str) -> bool:
    """Whether ``sha`` is an ancestor of HEAD. A commit this clone does not have is not."""
    done = subprocess.run(["git", "merge-base", "--is-ancestor", sha, "HEAD"],
                          cwd=repo_root, capture_output=True, encoding="utf-8", env=git_environment())
    return done.returncode == 0


def written_by_a_handoff(roots: Roots, register: Register) -> Callable[[str], bool]:
    """Whether a path — as git names it, relative to the work tree's top — is a file a schema-2
    handoff writes: a shared role's file, or anything under the layout's arcs or sessions folder
    (an arc's role files, its ``arc.yaml`` and its entries are all under the first; the no-arc
    entries and ``LATEST`` under the second). Nothing is, when the tracking root lies outside the
    repository (``Roots.is_external``): no commit of this history can touch it, and no process is started
    to say so. In-repo, the names compared are git's own, so the root's name is spelled as the project's
    git INDEX holds it (``SubprocessGit.name_git_holds``; T-194) — a NAME compared with names git printed,
    never a pathspec — and ``roots.project`` already is the top of the work tree, so git is not asked for it
    again."""
    if roots.is_external:
        return lambda name: False
    root = SubprocessGit(roots.project).name_git_holds(roots.tracking)
    base = "" if root == "." else f"{root}/"
    files = {base + role["file"] for role in register.values() if role["scope"] == "shared"}
    folders = (f"{base}{register.layout.arcs}/", f"{base}{shared_sessions_folder(register)}/")
    return lambda name: name in files or name.startswith(folders)


def list_since(repo_root: Path, sha: str, dropped: Callable[[str], bool]) -> List[str]:
    """The subjects of ``<sha>..HEAD`` — first parents, no merges, newest first — without the
    commits whose EVERY changed file satisfies ``dropped``. A commit that changes no file is kept:
    it does not touch only a handoff's files."""
    output = run_git(repo_root, "-c", "core.quotePath=false", "log", *LIST_FLAGS,
                     "--name-only", "--format=%x1e%s%x1f", f"{sha}..HEAD")
    subjects = []
    for record in output.split("\x1e")[1:]:
        subject, _, names = record.partition("\x1f")
        files = [name for name in names.splitlines() if name]
        if files and all(dropped(name) for name in files):
            continue
        subjects.append(subject)
    return subjects


def _the_arc_and_its_boundary(project: Path, arc: str) -> Tuple[Roots, Register, str, Optional[str]]:
    """``project``'s roots and register, the arc ``arc`` as its folder spells it (``keys.
    arc_name_as_its_folder_spells``; T-194, AB-D31 (4) — every note harvest prints then names the folder, in
    whatever letter case it was typed) and its recorded boundary (``recorded_boundary``). Raises ``RegistryError``
    / ``RootError`` / ``ArcError`` when the arc cannot be found."""
    roots = resolve_roots(project)
    register = load_register(roots.registry, schemas=(1, 2))
    check_v1_register_fits(roots, register)
    arc = arc_name_as_its_folder_spells(roots, register, arc)
    return roots, register, arc, recorded_boundary(roots, register, arc)


def _harvest_arc(project: Path, arc: str, out: TextIO, err: TextIO) -> Optional[int]:
    """Print the arc's harvest and return 0; return 2 when the arc cannot be found; return ``None``
    — after a note on ``err`` — when its record cannot be used and the legacy boundary must be.
    ``project`` is the PROJECT root: the register and the tracking root are looked up from it."""
    repo_root = project
    try:
        roots, register, arc, sha = _the_arc_and_its_boundary(project, arc)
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
    for subject in list_since(repo_root, sha, written_by_a_handoff(roots, register)):
        print(subject, file=out)
    return 0


def _project(args) -> Path:
    """The PROJECT root (T-190): the top of the work tree ``--repo-root`` names, else of the one the command runs
    in — its symlinks resolved first, as harvest always took it. The arc's files hang off the project, so with
    ``--arc`` and no ``--repo-root`` a folder in no work tree is refused (``NotInAWorkTree``, git's words) — not
    looked for under the folder the command happens to run in."""
    given = (args.repo_root or Path(".")).resolve()
    if args.arc is not None and args.repo_root is None:
        return git_work_tree_top(given)
    return work_tree_top(given)


def main(
    argv: Optional[Sequence[str]] = None,
    *,
    out: TextIO = sys.stdout,
    err: TextIO = sys.stderr,
) -> int:
    """``st-harvest [--repo-root PATH] [--arc NAME]`` — returns the exit code.

    ``--arc`` (the arc's folder name) harvests from the arc's recorded boundary — see the module
    doc — and falls through to the steps below, with a note, when that record cannot be used.

    ``--repo-root`` names the project: its symlinks are resolved, as harvest always took it, and the top
    of its work tree is taken (T-190; ``_project``). Default: the top of the work tree the command runs
    in. ``argv`` of ``None`` means ``sys.argv[1:]``. Then:
    1. ``boundary = find_boundary(repo_root)``; when its ``sha`` is ``None``, print
       ``FALLBACK_NOTE`` to ``err``.
    2. Print each subject from ``list_subjects(repo_root, boundary)`` to ``out``, one per line.
    3. Return 0. If ``list_subjects`` raises ``GitError``, write its ``stderr`` to ``err`` and return
       its ``returncode``.
    """
    use_utf8_output()
    parser = argparse.ArgumentParser(description="Harvest commits for session handoff")
    parser.add_argument("--repo-root", type=Path, default=None)
    parser.add_argument("--arc", default=None, metavar="NAME")
    args = parser.parse_args(argv)

    try:
        repo_root = _project(args)
    except NotInAWorkTree as exc:
        print(f"st-harvest: {str(exc).strip() or 'not inside a git repository'}", file=err)
        return 2

    if args.arc is not None:
        done = _harvest_arc(repo_root, args.arc, out, err)
        if done is not None:
            return done

    boundary = find_boundary(repo_root)
    if boundary.sha is None:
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
