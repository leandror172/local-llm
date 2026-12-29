"""What the other refs say about ONE arc (session-arcs AB-D23; T-154 (a) and (c)).

An arc's ``arc.yaml`` in this checkout says where the arc is — as far as this branch's history knows.
After a ``bind`` or a ``close`` made on another branch, the branch the arc left still holds
``status: open, branch: <old>``, and every guard that reads only this checkout passes. So the three
writers that act on an existing arc — a handoff (``handoff.schema2``), ``st-arc close`` and
``st-arc bind`` (``arcs.lifecycle``) — ask here first, and each words its own refusal.

**The rule (AB-D23, AB-D24).** A ref's record of the arc is NEWS when it differs from this checkout's
in ``status`` or ``branch``, the commit that last changed that ``arc.yaml`` on that ref is not in
HEAD's history, and the ref is not a LEFTOVER. A differing record whose last change IS in HEAD's
history is merely older and is not news: the branch a ``bind`` left, a sibling that synced it, an arc
reopened by hand after its close. ``last_handoff_head``, ``phase`` and ``title`` are not compared:
they move with every handoff.

**A leftover (AB-D24; T-154 (b)).** A rebase or a squash-merge lands a branch's work under OTHER
commits, so the old branch — or its remote-tracking copy — holds a record whose last change HEAD
never receives. What both keep is the record's TEXT. A ref is a leftover when its record's text is in
HEAD's history of the file AND the ref's own history of the file holds none of the states HEAD
reached after that one: it never saw what came next. A ref that DID see a later state and holds an
earlier text again undid a move — ``bind`` to another branch and back, with no handoff between — and
is news. The commit test stays first: HEAD's own undo must not turn its past into news.

Refs are local branches and remote-tracking refs AS THEY ARE: nothing is fetched, so a close pushed
from another clone counts once ``git fetch`` has brought it. A record that cannot be read is not
looked at: ``bind`` and ``close`` write every record they move an arc with, so an unreadable one is
hand-made junk, and a junk ref must not block the arc (``st-arc list`` shows it).

**The cost.** The arc's name is known, so its one file is asked for on every ref through ONE
``git cat-file --batch`` after ONE ``git for-each-ref`` — two git processes however many refs there
are — and each blob is parsed once however many refs carry it. Only a ref whose record differs costs
more: a ``git log -1`` and a ``git merge-base`` — and, when that says the change is not in HEAD's
history, the ref's history of the file (``git log --raw``), with HEAD's read once for them all. (``keys.scan_arcs`` answers a wider question — every
arc on every ref — by listing the arcs folder once per ref: 1.4 s on 34 refs against 0.27 s here.)

Git is read through an injected adapter (``handoff.gitio.SubprocessGit``): ``branch_refs``,
``objects_on_refs``, ``last_commit_changing``, ``contains`` and ``file_states``. The path is handed in
ABSOLUTE (the store seam), and the adapter decides how git is asked for it on a disk that ignores letter
case (``spellings_on_a_ref``; T-194).
"""

from __future__ import annotations

from pathlib import Path
from typing import Dict, List, Optional, Tuple

from sessiontracking import fileio
from sessiontracking.arc import ArcError, ArcMeta, parse_arc
from sessiontracking.register.schema import ARC_FILE

#: ``(ref, the record that ref holds)``.
Sighting = Tuple[str, ArcMeta]


def news_elsewhere(git, arc_file: Path, meta: ArcMeta) -> List[Sighting]:
    """Every ref holding a record of the arc at the ABSOLUTE ``arc_file`` that is news to this
    checkout, whose own record is ``meta`` — in ref order, one row per ref. Empty: nothing this
    clone has says the arc is anywhere else."""
    unseen = [(ref, theirs) for ref, theirs in records_on_refs(git, arc_file)
              if _moves_the_arc(theirs, meta) and _is_news(git, ref, arc_file)]
    if not unseen:
        return []
    ours = git.file_states("HEAD", arc_file)
    return [(ref, theirs) for ref, theirs in unseen if not _is_a_leftover(git.file_states(ref, arc_file), ours)]


def records_on_refs(git, arc_file: Path) -> List[Sighting]:
    """``(ref, record)`` for every local branch and remote-tracking ref that holds a READABLE record
    at the ABSOLUTE ``arc_file``, in ref order — two git processes, whatever the number of refs."""
    refs = git.branch_refs()
    parsed: Dict[str, Optional[ArcMeta]] = {}  # by object id: each blob read once
    records = []
    for ref, found in zip(refs, git.objects_on_refs([(ref, arc_file) for ref in refs])):
        if found is None:
            continue
        oid, _, content = found[1]
        if oid not in parsed:
            parsed[oid] = _read(content)
        if parsed[oid] is not None:
            records.append((ref, parsed[oid]))
    return records


def _read(content: bytes) -> Optional[ArcMeta]:
    """The record a git object holds, or ``None`` when it cannot be read as one. The object's type is
    not asked: a folder or a submodule at the file's path does not parse as a record either."""
    try:
        return parse_arc(content.decode(fileio.ENCODING), source=ARC_FILE)
    except (UnicodeDecodeError, ArcError):
        return None


def _moves_the_arc(theirs: ArcMeta, ours: ArcMeta) -> bool:
    """Whether a record says something else about where the arc is: its status or its branch."""
    return (theirs.status, theirs.branch) != (ours.status, ours.branch)


def _is_news(git, ref: str, arc_file: Path) -> bool:
    """Whether the change that put ``ref``'s record there is missing from HEAD's history."""
    last = git.last_commit_changing(ref, arc_file)
    return last is None or not git.contains(last, "HEAD")


def _is_a_leftover(theirs: List[str], ours: List[str]) -> bool:
    """Whether a ref is what a rebase or a squash-merge left behind (AB-D24). ``theirs`` and ``ours``
    are the file's states in the ref's history and in HEAD's, newest first: the ref's current text is
    one HEAD has held, and the ref never saw any state HEAD reached after it."""
    if not theirs or theirs[0] not in ours:
        return False
    later = ours[:ours.index(theirs[0])]
    return not any(state in theirs for state in later)


# ---- the words every refusal shares -----------------------------------------------------------------

def says(news: List[Sighting]) -> str:
    """``refs/heads/main says it is closed, on branch 'main'; …`` — each ref and where its record puts
    the arc."""
    return "; ".join(f"{ref} says it is {_where_it_is(theirs)}" for ref, theirs in news)


def _where_it_is(meta: ArcMeta) -> str:
    return f"closed, on branch '{meta.branch}'" if meta.status == "closed" else f"bound to branch '{meta.branch}'"


def leftover(news: List[Sighting]) -> str:
    """The other remedy (T-154 (b)'s false alarm): after a rebase or a squash-merge a leftover branch
    keeps a record whose last change HEAD never receives, and merging it is wrong. Whoever reads a
    refusal may be an agent — so this says whose decision the deleting is, and orders nothing."""
    return (f"If `{short(news[0][0])}`'s work already landed here another way (a squash-merge, a rebase), it "
            f"is a leftover and merging it is the wrong remedy: deleting that branch clears this refusal. "
            f"That is the user's decision — ask them, and delete nothing without their confirmation.")


def short(ref: str) -> str:
    """A branch's name as ``git merge`` takes it: ``main``, ``origin/main``."""
    for prefix in ("refs/heads/", "refs/remotes/"):
        if ref.startswith(prefix):
            return ref[len(prefix):]
    return ref
