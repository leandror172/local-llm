"""What ``st-tracking install`` asks git of the repository it runs in (step 4.1; the mends after review 4.1-2).

**R3 — a sentence about the repository is asked of git, not remembered from this run**, and a command it prints works
from any folder. Each question here is one git answer; none is kept from an earlier step of the run.

- ``work_tree_top`` — the top of the work tree a folder is in, or ``None`` where no ``.git`` lies at or above the
  folder (asked of the disk). Where one does and git gives no answer — git not on ``PATH``, a repository of another
  owner, a format git does not know, a broken ``.git`` — that is not "no repository": ``GitGivesNoAnswer``, in git's
  own words (review 4.1-2 A2). Decided from the disk, never by matching git's text.
- ``ignoring_rules`` — which of the paths the install places git ignores, and by which rule (A5);
- ``uncommitted`` — which of the files the install places are not committed, whoever wrote them (A7, V1);
- ``uncommitted_links`` — which links on the way to them are not committed, asked by their own spelling (N4);
- ``committed`` — whether HEAD holds a file (the register: after it, ``.tracking/`` is the user's work in progress);
- ``branches_holding`` — the other branches of the clone that hold a file (Q2, ruled 2026-12-16), a ref already in
  HEAD's history aside (N6).
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

from sessiontracking.gitenv import git_environment
from sessiontracking.handoff.gitio import SubprocessGit, ignores_letter_case, pathspec_for
from sessiontracking.roots import NotInAWorkTree, git_work_tree_top

HEADS, REMOTES = "refs/heads/", "refs/remotes/"


class GitGivesNoAnswer(Exception):
    """git gives no answer for a folder a ``.git`` lies at or above; the message holds git's own words."""


def work_tree_top(start: Path) -> Optional[Path]:
    """The top of the work tree ``start`` is in; ``None`` when no ``.git`` lies at or above it (module doc)."""
    try:
        return git_work_tree_top(start)
    except (NotInAWorkTree, OSError) as exc:
        dotgit = _git_entry_at_or_above(start)
        if dotgit is None:
            return None
        raise GitGivesNoAnswer(f"git gives no answer for {start}, though {dotgit} lies at or above it: "
                               f"{str(exc).strip()}. The install cannot tell which repository this is, so it writes "
                               f"nothing. Mend what git says and run again.") from exc


def _git_entry_at_or_above(start: Path) -> Optional[Path]:
    """The nearest ``.git`` (folder or file) at or above the FOLDER ``start``; ``None`` for no folder, or none."""
    folder = Path(start).absolute()
    if not folder.is_dir():
        return None
    return next((each / ".git" for each in (folder, *folder.parents) if os.path.lexists(each / ".git")), None)


def ignoring_rules(top: Path, names: Sequence[str]) -> Dict[str, str]:
    """Of ``names`` — paths below the top, a folder ending in ``/`` — those git ignores, each with the rule that does:
    ``<file>:<line>: <pattern>``. ONE ``git check-ignore -v``; a tracked file is never ignored, and a rule that takes a
    file back (``!…``) ignores nothing. No names: no process."""
    if not names:
        return {}
    answer = subprocess.run(["git", "check-ignore", "-v", "-z", "--stdin"], cwd=top, capture_output=True,
                            input="".join(f"{name}\0" for name in names), encoding="utf-8",
                            errors="surrogateescape", env=git_environment())
    if answer.returncode not in (0, 1):
        raise GitGivesNoAnswer(f"git check-ignore gives no answer in {top}: {answer.stderr.strip()}")
    return _rules_by_name(answer.stdout.split("\0"))


def _rules_by_name(fields: Sequence[str]) -> Dict[str, str]:
    """``check-ignore -v -z``'s fields, four to a path — source, line, pattern, path — as ``{path: rule}``, the
    rules that take a file back left out."""
    records = [fields[at:at + 4] for at in range(0, len(fields) - 3, 4)]
    return {path: f"{source}:{line}: {pattern}" for source, line, pattern, path in records
            if not pattern.startswith("!")}


def uncommitted(top: Path, paths: Sequence[Path]) -> List[Path]:
    """Those of ``paths`` (absolute, in the repository) that git says are not committed as they are on disk: new,
    changed or deleted — each asked through the engine's adapter (``SubprocessGit.is_clean``), which hands git the
    pathspec right for this disk (T-194). An ignored file that git does not track is not listed by git: not named."""
    git = SubprocessGit(top)
    try:
        return [path for path in paths if not git.is_clean([path])]
    except subprocess.CalledProcessError as exc:
        raise GitGivesNoAnswer(f"git status gives no answer in {top}: {(exc.stderr or '').strip()}") from exc


def uncommitted_links(top: Path, links: Sequence[Tuple[str, ...]]) -> List[str]:
    """Those of ``links`` — symbolic links below the top on the way to a placement, each as its parts SPELLED below
    it — that git says are not committed, named ``a/b`` (N4, check 4.1-4 V5, V6). A link is asked by its own spelling:
    the engine's adapter places a path by identity, and a link's identity is its target's. Handed to git as the
    adapter hands a path (``gitio.pathspec_for``; T-194)."""
    blind = ignores_letter_case(top)
    return ["/".join(parts) for parts in links if _status_of_a_link(top, parts, blind)]


def _status_of_a_link(top: Path, parts: Tuple[str, ...], blind: bool) -> str:
    """``git status --porcelain`` of the one entry ``parts`` names, unresolved; ``GitGivesNoAnswer`` when git fails."""
    flag = "--no-literal-pathspecs" if blind else "--literal-pathspecs"
    answer = subprocess.run(["git", flag, "status", "--porcelain", "--", pathspec_for(parts, any_letter_case=blind)],
                            cwd=top, capture_output=True, encoding="utf-8", errors="surrogateescape",
                            env=git_environment())
    if answer.returncode != 0:
        raise GitGivesNoAnswer(f"git status gives no answer in {top}: {answer.stderr.strip()}")
    return answer.stdout.strip()


def committed(top: Path, path: Path) -> bool:
    """Whether HEAD's tree holds ``path`` — by the engine's ref read (``SubprocessGit.objects_on_refs``), which hands
    git the spellings right for this disk. A repository with no commit holds none."""
    try:
        return SubprocessGit(top).objects_on_refs([("HEAD", path)])[0] is not None
    except subprocess.CalledProcessError as exc:
        raise GitGivesNoAnswer(f"git gives no answer about HEAD in {top}: {(exc.stderr or '').strip()}") from exc


def branches_holding(top: Path, path: Path) -> List[str]:
    """Every local branch and remote-tracking ref of the clone, the checked-out branch and a ref already in HEAD's
    history aside, whose tree holds ``path`` — by the engine's scan of the refs: ``SubprocessGit.branch_refs`` and ``objects_on_refs``, the two calls
    ``arcs.elsewhere.records_on_refs`` is made of. Nothing fetched. A scan git cannot answer is ``GitGivesNoAnswer``,
    never "none"."""
    git = SubprocessGit(top)
    try:
        current = git.current_branch()
        refs = [ref for ref in git.branch_refs() if ref != f"{HEADS}{current}"]
        found = git.objects_on_refs([(ref, path) for ref in refs])
    except subprocess.CalledProcessError as exc:
        raise GitGivesNoAnswer(f"git gives no answer about the branches of {top}: {(exc.stderr or '').strip()}") \
            from exc
    return [_branch_name(ref) for ref, held in zip(refs, found) if held is not None and not _merged_here(top, ref)]


def _merged_here(top: Path, ref: str) -> bool:
    """Whether ``ref`` is already in HEAD's history (``git merge-base --is-ancestor``): merging it brings nothing
    back, so the conflict it would be refused for cannot come (N6, check 4.1-4 V9). A HEAD with no commit, or a git
    that cannot tell, answers "not merged": the refusal stands."""
    answer = subprocess.run(["git", "merge-base", "--is-ancestor", ref, "HEAD"], cwd=top, capture_output=True,
                            encoding="utf-8", errors="surrogateescape", env=git_environment())
    return answer.returncode == 0


def _branch_name(ref: str) -> str:
    """A ref as a user names the branch: ``main``, ``origin/main``."""
    return ref[len(HEADS):] if ref.startswith(HEADS) else ref[len(REMOTES):]
