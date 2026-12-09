"""The generated views of a session summary (session-arcs step 2.2; ARC-D6, ARC-D8, AB-D15).

**The open-arc list** (``kind: arcs``; slice A). "Store only what git cannot tell … derive the rest
at resume time: whether that branch exists, how far it is ahead of master, whether it is merged. A
stored ``merged`` flag would go stale; git cannot" (ARC-D8). Arcs are read from EVERY ref with
``st-arc list``'s reader and its rule for which record speaks for an arc (``arcs.keys.scan_arcs``,
``arcs.listing.arc_rows``) — so an arc that has not merged into this branch is listed. Nothing is
fetched. "master" is the remote's default branch, ``refs/remotes/origin/HEAD``, as for
``st-arc start``; where it is not set, no state is derived.

One line per OPEN arc, by folder name. A line starting ``!`` says that refs disagree on where an arc
is — its status or its branch; a record that differs only in what every handoff moves is not a
disagreement — or that a record cannot be read.

Git is read through ``handoff.gitio.SubprocessGit`` — the layering exception ``arcref`` describes.
"""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import List, Optional

from sessiontracking.arcs.elsewhere import says, short
from sessiontracking.arcs.keys import WORKING_TREE, scan_arcs
from sessiontracking.arcs.listing import ArcRow, arc_rows
from sessiontracking.handoff.gitio import SubprocessGit

from .arcref import HEADS, names_branch

REMOTE_HEAD = "refs/remotes/origin/HEAD"


def open_arc_lines(project: Path, arcs_folder: Path) -> List[str]:
    """The open-arc list for the repository at ``project``, whose arcs live under the ABSOLUTE
    ``arcs_folder``. Empty when there is no open arc — or no repository to ask."""
    git = SubprocessGit(project)
    try:
        scan = scan_arcs(git, arcs_folder)
        refs = git.branch_refs()
    except (subprocess.CalledProcessError, FileNotFoundError):
        return []
    default = _default_branch(git)
    local = [ref[len(HEADS):] for ref in refs if ref.startswith(HEADS)]
    lines: List[str] = []
    for row in arc_rows(scan, local, git.contains):
        if row.shown.meta.status != "open":
            continue
        lines.append(_arc_line(git, row, refs, default))
        lines.extend(_disagreement(row))
    lines.extend(f"! {item.name}: its record cannot be read ({', '.join(item.where)}): {' '.join(item.reason.split())}"
                 for item in scan.unreadable)
    return lines


def _default_branch(git: SubprocessGit) -> Optional[str]:
    """The ref ``origin/HEAD`` names, or ``None`` when it is not set (never fetched)."""
    try:
        return git._run(["symbolic-ref", "--quiet", REMOTE_HEAD]).stdout.strip() or None
    except subprocess.CalledProcessError:
        return None


def _arc_line(git: SubprocessGit, row: ArcRow, refs: List[str], default: Optional[str]) -> str:
    meta = row.shown.meta
    name = f"{meta.key} {row.shown.name} — open"
    ref = _branch_ref(refs, meta.branch)
    if ref is None:
        return f"{name}, no current branch (its record names `{meta.branch}`)"
    where = f"`{short(ref)}`" + ("" if ref.startswith(HEADS) else " (no local branch)")
    if default is None:
        return f"{name}, {where}"
    ahead = int(git._run(["rev-list", "--count", f"{default}..{ref}", "--"]).stdout.strip())
    state = f"{ahead} ahead of {short(default)}" if ahead else f"merged into {short(default)}"
    return f"{name}, {where}, {state}"


def _branch_ref(refs: List[str], branch: str) -> Optional[str]:
    """The local branch ``branch``, else a remote-tracking copy of it, else ``None``."""
    if f"{HEADS}{branch}" in refs:
        return f"{HEADS}{branch}"
    return next((ref for ref in refs if names_branch(ref, branch)), None)


def _disagreement(row: ArcRow) -> List[str]:
    """One line when another ref's record puts the arc elsewhere — another status or branch."""
    shown = row.shown.meta
    elsewhere = [(where, other.meta) for other in row.others
                 if (other.meta.status, other.meta.branch) != (shown.status, shown.branch)
                 for where in other.where if where != WORKING_TREE]
    if not elsewhere:
        return []
    return [f"! {row.shown.name}: refs disagree on where it is — {says(elsewhere)} (`st-arc list` shows every record)"]
