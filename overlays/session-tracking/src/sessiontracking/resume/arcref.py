"""An arc read from a REF, for a checkout whose working tree does not hold it (session-arcs step
2.1, slice B; ARC-D11, ARC-D14).

"In-branch mode, a worktree created from master may not contain the arc's unmerged files at all, so
resume reads them from the arc's bound branch with ``git show <branch>:<path>``, without touching the
working tree." This module answers which ref that is, and reads from it.

**The ref (user, 2026-12-08): the self-consistent one.** Among the local branches and
remote-tracking refs that hold a readable record of the arc, a ref whose ``arc.yaml`` names that
same branch. A local branch is taken before any remote-tracking copy: it is the arc's latest in this
clone. With no such ref, or several, nothing is read — ``ArcRefRefusal`` says what each ref says.
Refs are read AS THEY ARE; nothing is fetched.

Only the ARC's own files are read from the ref — its ``scope: arc`` regions and its session entries.
Shared regions are the checkout's own.

**Under an EXTERNAL tracking root none of this arises** (step 3.4; ARC-D14: "In external mode none of
this arises"): the store's one folder holds every arc and no ref of the project holds a tracking file.
``arc_on_a_ref`` is what the command calls: told that no ref holds an arc (``arcs.keys.refs_hold_arcs``,
asked once in ``resume.cli``), it reads no ref and refuses an arc the folder lacks in words true there.

Git is read through ``handoff.gitio.SubprocessGit`` (``objects_on_refs``, ``spellings_on_a_ref``, and
``arcs.elsewhere.records_on_refs`` over it). That is ``resume`` importing from ``handoff``, which
the package's layering says not to do: the adapter is the store seam, a primitive that lives in
``handoff`` by history.
"""

from __future__ import annotations

import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional, Tuple

from sessiontracking import fileio
from sessiontracking.arc import ArcMeta
from sessiontracking.arcs.elsewhere import records_on_refs, says
from sessiontracking.arcs.keys import NOT_FETCHED
from sessiontracking.handoff.gitio import SubprocessGit

HEADS = "refs/heads/"


class ArcRefRefusal(Exception):
    """No ref can be read as the arc's branch; the message says what each ref holds."""


@dataclass(frozen=True)
class ArcOnRef:
    """One arc's files as ``ref`` holds them. Paths are handed in ABSOLUTE (the store seam)."""

    git: SubprocessGit
    ref: str

    def read(self, path: Path) -> Optional[str]:
        """The text of the file at ``path`` on the ref; ``None`` when the ref holds no such file."""
        found = self.git.objects_on_refs([(self.ref, path)])[0]
        if found is None or found[1][1] != "blob":
            return None
        return found[1][2].decode(fileio.ENCODING)

    def files_in(self, folder: Path) -> List[str]:
        """The names of the files directly inside ``folder`` on the ref; none when it has no such folder."""
        specs = [f"{spelled}/" for spelled in self.git.spellings_on_a_ref(folder)]
        listing = self.git._run(["--literal-pathspecs", "ls-tree", "-z", self.ref, "--", *specs])
        entries = (entry.partition("\t") for entry in listing.stdout.split("\0") if entry)
        return list(dict.fromkeys(path.rsplit("/", 1)[-1] for info, _, path in entries if info.split()[1] == "blob"))

    def name(self, path: Path) -> str:
        """``<ref>:<path from the top of the repository>`` — what ``git show`` takes."""
        spellings = self.git.spellings_on_a_ref(path)
        found = self.git.objects_on_refs([(self.ref, path)])[0] if len(spellings) > 1 else None
        return found[0] if found is not None else f"{self.ref}:{spellings[0]}"


def arc_on_its_branch(project: Path, arc_file: Path, arc: str) -> ArcOnRef:
    """The arc whose record is the ABSOLUTE ``arc_file``, on the ref that names itself as its branch.
    Raises ``ArcRefRefusal`` when no ref does, or more than one."""
    git = SubprocessGit(project)
    records = _records(git, arc_file)
    if not records:
        raise ArcRefRefusal(
            f"arc {arc!r} is not in this checkout, and no branch this clone has holds it (there is no "
            f"{arc_file}, here or on any ref). The summary takes the arc's FOLDER name; `st-arc list` "
            f"shows every arc and where it is. ({NOT_FETCHED}.)")
    own = [(ref, meta) for ref, meta in records if names_branch(ref, meta.branch)]
    local = [found for found in own if found[0].startswith(HEADS)]
    chosen = local or own
    if len(chosen) == 1:
        return ArcOnRef(git, chosen[0][0])
    if not chosen:
        raise ArcRefRefusal(
            f"arc {arc!r} is not in this checkout, and no ref names itself as its branch: "
            f"{says(records)}. Check out the branch the arc is bound to, or merge it here. ({NOT_FETCHED}.)")
    raise ArcRefRefusal(
        f"arc {arc!r} is not in this checkout, and {len(chosen)} refs each name themselves as its branch: "
        f"{says(chosen)}. An arc is on one branch — check out the one it is really on, and read it "
        f"there. ({NOT_FETCHED}.)")


def arc_on_a_ref(project: Path, arc_file: Path, arc: str, *, refs_hold_arcs: bool) -> ArcOnRef:
    """The arc whose record the tracking root's folder does not hold, on the ref that does: in-repo,
    ``arc_on_its_branch``. Where no ref can hold an arc — ``refs_hold_arcs`` false, the answer
    ``arcs.keys.refs_hold_arcs`` gives for an EXTERNAL tracking root (session-arcs step 3.4) — there is no
    such ref: raises ``ArcRefRefusal`` in the words true there."""
    # NOT looked for on a ref where no ref holds an arc (AB-D25), as ``arcs.lifecycle._news_elsewhere``: the
    # store's ONE folder holds every arc, so one that is not in it does not exist. Decided from the answer
    # handed in — never learnt by catching the ``StoreError`` a store path raises in the project's adapter.
    if not refs_hold_arcs:
        raise _not_in_the_store(arc, arc_file)
    return arc_on_its_branch(project, arc_file, arc)


def _not_in_the_store(arc: str, arc_file: Path) -> ArcRefRefusal:
    """What ``st-resume <arc>`` says of an arc an EXTERNAL store's folder does not hold. The in-repo
    sentences — "not in this checkout", "no branch this clone has holds it", "nothing was fetched" — are
    false there: no checkout holds tracking files, and no ref was read. (``st-arc bind`` / ``close`` say the
    same kind of thing in their own words, ``arcs.lifecycle._uncommitted_in_the_store`` — duplicated, not
    imported: ``resume`` does not import the arc commands.)"""
    arcs_folder = arc_file.parent.parent
    return ArcRefRefusal(
        f"arc {arc!r} is not in the tracking store: there is no {arc_file}, and under an external tracking "
        f"root the store's folder {arcs_folder} is the only place an arc lives — no branch of the project "
        f"holds one, so no ref was read. The summary takes the arc's FOLDER name; `st-arc list` shows the "
        f"arcs that exist.")


def _records(git: SubprocessGit, arc_file: Path) -> List[Tuple[str, ArcMeta]]:
    try:
        return records_on_refs(git, arc_file)
    except (subprocess.CalledProcessError, FileNotFoundError):
        return []  # not a git repository, or no git: there is no ref to hold it


def names_branch(ref: str, branch: str) -> bool:
    """Whether ``ref`` is the local branch ``branch`` or a remote-tracking copy of it. (A second copy
    of ``arcs.lifecycle._names_branch``: ``resume`` does not import the arc commands.)"""
    if ref == f"{HEADS}{branch}":
        return True
    parts = ref.split("/", 3)
    return ref.startswith("refs/remotes/") and len(parts) == 4 and parts[3] == branch
