"""The first lines of an arc's summary: which arc, and where this checkout stands to it (session-arcs
step 2.1, slice C; ARC-D8, ARC-D11, ARC-D14).

The design's table for ``session-resume <arc>``: on the arc's bound branch — ready; on another
branch — ``bind`` is offered, with a WARNING when the arc's previous branch holds commits this one
lacks (``git rev-list --count HEAD..<old>``: bound here, the arc would leave its latest files
behind); on a detached HEAD — reported, with what to do. "The tracking tools never create branches",
and resume reads: these are lines in the summary, never a refusal.

The previous branch is the one the arc's record names — the local branch and any remote-tracking
copy of it, read as they are; nothing is fetched. A closed arc is said to be closed and is offered
no ``bind``: it is reopened by hand first. Where git cannot answer (no repository), the arc is named
and nothing is said about the checkout.
"""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import List

from sessiontracking.arc import ArcMeta
from sessiontracking.handoff.gitio import SubprocessGit

from .arcref import names_branch
from .engine_warning import EngineWarning

#: A warning line starts with this.
WARNING = "! "


def where_lines(project: Path, arc: str, meta: ArcMeta) -> List[str]:
    """The line naming arc ``arc`` (its folder name; ``meta`` its record) and this checkout's place,
    then one warning line per ref of the arc's branch that holds commits HEAD lacks."""
    name = f"arc {arc!r} ({meta.key})"
    if meta.status != "open":
        return [f"{name}: closed, last on branch '{meta.branch}'."]
    bound = f"{name}: open, bound to branch '{meta.branch}'"
    git = SubprocessGit(project)
    try:
        branch = git.current_branch()
    except (subprocess.CalledProcessError, FileNotFoundError):
        return [f"{bound}."]  # no repository, or no git: nothing to say about the checkout
    if branch == meta.branch:
        return [f"{bound} — this checkout is on it."]
    if branch is None:
        here = (f"{bound} — this worktree has no branch (a detached HEAD). Create one your usual way (or let "
                f"your harness do it), then move the arc to it with `st-arc bind {arc}`.")
    else:
        here = (f"{bound} — this checkout is on '{branch}'. A handoff for the arc is refused here: switch to "
                f"'{meta.branch}', or move the arc here with `st-arc bind {arc}`.")
    return [here] + _commits_left_behind(git, meta.branch)


def _commits_left_behind(git: SubprocessGit, branch: str) -> List[str]:
    lines = []
    for ref in git.branch_refs():
        if not names_branch(ref, branch):
            continue
        count = int(git._run(["rev-list", "--count", f"HEAD..{ref}", "--"]).stdout.strip())
        if count:
            commits = "1 commit" if count == 1 else f"{count} commits"
            lines.append(EngineWarning(
                f"{WARNING}{ref} holds {commits} this branch lacks: bound here, the arc would leave them behind — "
                f"merge it first. (Refs are read as they are; nothing was fetched.)"))
    return lines
