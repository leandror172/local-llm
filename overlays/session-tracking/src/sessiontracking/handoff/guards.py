"""Where a handoff may run: the branch guards (session-arcs step 1.5; ARC-D12, ARC-D14, AB-D18).

- An arc binds ONE branch. A handoff for the arc from any other branch is refused: two branches
  writing one arc's entries would merge cleanly with duplicate numbers, and moving an arc is an
  explicit ``bind`` (ARC-D11).
- A detached HEAD is refused for every schema-2 handoff, arc or not: a commit there belongs to no
  branch and is lost when the worktree goes (the Codex app creates its worktrees detached). The
  tools never create a branch (ARC-D14) — they say so and stop.

Pure functions over what the caller read: the arc's metadata, and
``SubprocessGit(<project>).current_branch()`` — the PROJECT's branch, whichever repository holds the
tracking files. ``st-handoff`` calls them from step 1.6, where it learns arcs and schema 2; a
schema-1 handoff runs neither.
"""

from __future__ import annotations

from typing import Optional

from sessiontracking.arc import ArcMeta

_NO_BRANCH = "this worktree has no branch (a detached HEAD) — create one your usual way"


class BranchError(Exception):
    """The checkout is not somewhere this handoff may commit; the message says what to do."""


def check_on_a_branch(branch: Optional[str]) -> None:
    """A handoff outside any arc: refuse a detached HEAD (``branch`` is ``None``)."""
    if branch is None:
        raise BranchError(f"{_NO_BRANCH}, then hand off again. A commit made here would belong to no "
                          f"branch.")


def check_arc_on_a_branch(branch: Optional[str], *, arc: str) -> None:
    """A handoff for the arc in folder ``arc``: refuse a detached HEAD. Callable BEFORE the arc's
    ``arc.yaml`` is read (step 1.6): on a detached checkout that file may not even be there, and
    "no such file" would hide the cause."""
    if branch is None:
        raise BranchError(f"{_NO_BRANCH} (or let Codex do it), then bind the arc to it: "
                          f"`st-arc bind {arc}`.")


def check_bound_branch(meta: ArcMeta, branch: Optional[str], *, arc: str) -> None:
    """A handoff for the arc in folder ``arc``: refuse a detached HEAD, and any branch but the one
    the arc is bound to."""
    check_arc_on_a_branch(branch, arc=arc)
    if branch != meta.branch:
        raise BranchError(
            f"arc '{arc}' is bound to branch '{meta.branch}', and this checkout is on '{branch}'. "
            f"Switch to '{meta.branch}', or — if the arc continues here — move it: "
            f"`st-arc bind {arc}`.")
