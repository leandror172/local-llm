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

**Recent sessions** (``kind: recent_sessions``; slice B). "The session digest is GENERATED": each
entry carries its ``summary:``, and the view renders the newest N across arcs, sorted by the entry's
``written`` timestamp — "never a stored list" (ARC-D5, ARC-D6). A summary corrected in place shows as
it reads now. Sources (user, 2026-12-08): this checkout — the folder for sessions outside any arc
and every arc folder it holds — plus each OPEN arc's bound branch, which is where that arc's newest
entries are. An open arc is read from ONE place: its branch's ref when there is one and this
checkout is not on it, else this checkout; so an entry on both is listed once. A closed arc that
this checkout does not hold is not read. From each source only its newest N entries (by NUMBER) are
read: the newest N overall are among them. Every ref's folder is listed in one ``cat-file --batch``
and every entry read in another.

**Under an EXTERNAL tracking root** (session-arcs step 3.4; AB-D25) no ref of the project holds an arc:
the arcs and their entries are in the store's ONE folder. Both views are TOLD so — ``refs_hold_arcs``, the
one answer ``arcs.keys.refs_hold_arcs`` gives, asked once in ``resume.cli`` and carried here by
``steps.Context`` — and then read the folder alone: git is asked nothing about a store path, and an open
arc bound to another branch is not read from that branch's ref. The DERIVED state is still the PROJECT's
(ARC-D8): whether the arc's branch exists and how far it is ahead of the default branch. What the
project's refs cannot tell there is "merged" (``_state``).

Git is read through ``handoff.gitio.SubprocessGit`` — the layering exception ``arcref`` describes.
"""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import List, Optional, Tuple

from sessiontracking import fileio
from sessiontracking.arcs.elsewhere import says, short
from sessiontracking.arcs.keys import WORKING_TREE, printed_places, scan_arcs
from sessiontracking.arcs.listing import ArcRow, arc_rows
from sessiontracking.entry import Entry, EntryError, number_of, parse_entry
from sessiontracking.handoff.gitio import SubprocessGit
from sessiontracking.register import arc_sessions_folder, shared_sessions_folder

from .arcref import HEADS, names_branch

REMOTE_HEAD = "refs/remotes/origin/HEAD"
#: ``recent_sessions`` without a ``count:``.
DEFAULT_RECENT = 5


def _scan_and_refs(git: SubprocessGit, arcs_folder: Path, memo: dict, *, on_refs: bool):
    """``(every arc, the project's refs)`` — asked of git once per summary: ``memo`` is the summary's own
    (``steps.Context.memo``), and both views read it. The arcs are read on every ref and in the folder —
    or, with ``on_refs`` false, in the folder alone, and git is asked nothing about ``arcs_folder``. The
    refs are the PROJECT's either way: an arc's branch is a project branch. Raises what git raises."""
    if "arcs" not in memo:
        memo["arcs"] = (scan_arcs(git, arcs_folder, on_refs=on_refs), git.branch_refs())
    return memo["arcs"]


def open_arc_lines(project: Path, arcs_folder: Path, memo: Optional[dict] = None, *, refs_hold_arcs: bool) -> List[str]:
    """The open-arc list for the repository at ``project``, whose arcs live under the ABSOLUTE
    ``arcs_folder``. Empty when there is no open arc — or no repository to ask. ``refs_hold_arcs`` is
    the summary's one answer (module doc): false, the arcs are the folder's and git is asked only about
    the project's own branches."""
    git = SubprocessGit(project)
    try:
        scan, refs = _scan_and_refs(git, arcs_folder, {} if memo is None else memo, on_refs=refs_hold_arcs)
    except (subprocess.CalledProcessError, FileNotFoundError):
        return []
    default = _default_branch(git)
    local = [ref[len(HEADS):] for ref in refs if ref.startswith(HEADS)]
    lines: List[str] = []
    for row in arc_rows(scan, local, git.contains):
        if row.shown.meta.status != "open":
            continue
        lines.append(_arc_line(git, row, refs, default, refs_hold_arcs=refs_hold_arcs))
        lines.extend(_disagreement(row))
    lines.extend(_unreadable_line(item, refs_hold_arcs=refs_hold_arcs) for item in scan.unreadable)
    return lines


def _unreadable_line(item, *, refs_hold_arcs: bool) -> str:
    """The ``!`` line of a record that cannot be read. Its places are printed as ``st-arc`` prints them
    (``keys.printed_places``; T-175 item 2b): under an external root the folder is the tracking store."""
    seen = ", ".join(printed_places(item.where, on_refs=refs_hold_arcs))
    return f"! {item.name}: its record cannot be read ({seen}): {' '.join(item.reason.split())}"


def _default_branch(git: SubprocessGit) -> Optional[str]:
    """The ref ``origin/HEAD`` names, or ``None`` when it is not set (never fetched)."""
    try:
        return git._run(["symbolic-ref", "--quiet", REMOTE_HEAD]).stdout.strip() or None
    except subprocess.CalledProcessError:
        return None


def _arc_line(git: SubprocessGit, row: ArcRow, refs: List[str], default: Optional[str], *, refs_hold_arcs: bool) -> str:
    meta = row.shown.meta
    name = f"{meta.key} {row.shown.name} — open"
    ref = _branch_ref(refs, meta.branch)
    if ref is None:
        return f"{name}, no current branch (its record names `{meta.branch}`)"
    where = f"`{short(ref)}`" + ("" if ref.startswith(HEADS) else " (no local branch)")
    if default is None:
        return f"{name}, {where}"
    ahead = int(git._run(["rev-list", "--count", f"{default}..{ref}", "--"]).stdout.strip())
    return f"{name}, {where}, {_state(ahead, default, refs_hold_arcs=refs_hold_arcs)}"


def _state(ahead: int, default: str, *, refs_hold_arcs: bool) -> str:
    """What is said of an arc's branch against the default branch ``default``: how many commits ahead it
    is — or, at zero, that it is merged, WHERE THAT CAN BE TOLD. In-repo (``refs_hold_arcs``) a new arc's
    scaffold commit is on its own branch, so a branch at zero can only be one whose work was merged.
    Under an external root that commit is in the store: a branch just started and a branch already merged
    both stand at zero, and the project's refs cannot tell them apart — the count is said, with the same
    phrase as any other, and "merged" is not claimed."""
    if ahead == 0 and refs_hold_arcs:
        return f"merged into {short(default)}"
    return f"{ahead} ahead of {short(default)}"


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


# ---- recent sessions ---------------------------------------------------------------------------------

def recent_session_lines(project: Path, root: Path, register, count: int, memo: Optional[dict] = None, *,
                         refs_hold_arcs: bool) -> List[str]:
    """The newest ``count`` session entries, newest first, one line each — then a ``!`` line per entry
    that could not be read. ``root`` is the tracking root; ``register`` the register AS LOADED;
    ``refs_hold_arcs`` the summary's one answer (module doc): false, every entry is read from the folder."""
    git = SubprocessGit(project)
    here, on_refs = _sources(git, root, register, {} if memo is None else memo, refs_hold_arcs=refs_hold_arcs)
    texts = _newest_here(here, count) + _newest_on_refs(git, on_refs, count)
    entries: List[Entry] = []
    unreadable: List[str] = []
    for shown, text in texts:
        try:
            entries.append(parse_entry(text, source=shown))
        except (EntryError, UnicodeDecodeError) as exc:
            unreadable.append(f"! {shown} cannot be read: {exc.__cause__ or exc}")
    entries.sort(key=lambda entry: entry.written, reverse=True)
    return [_session_line(entry) for entry in entries[:count]] + unreadable


def _sources(git: SubprocessGit, root: Path, register, memo: dict, *,
             refs_hold_arcs: bool) -> Tuple[List[Path], List[Tuple[str, Path]]]:
    """Where the entries are read: ``(the folders read from this checkout, the (ref, folder) read from an
    arc's branch)`` — the folder for sessions outside any arc first, then each arc's."""
    here = [root / shared_sessions_folder(register)]
    on_refs: List[Tuple[str, Path]] = []
    for name, ref in _arcs_and_their_refs(git, root / register.layout.arcs, memo, refs_hold_arcs=refs_hold_arcs):
        folder = root / arc_sessions_folder(register, name)
        if ref is None:
            here.append(folder)
        else:
            on_refs.append((ref, folder))
    return here, on_refs


def _arcs_and_their_refs(git: SubprocessGit, arcs_folder: Path, memo: dict, *,
                         refs_hold_arcs: bool) -> List[Tuple[str, Optional[str]]]:
    """``(arc, ref)`` for every arc to read: ``ref`` is where an OPEN arc's entries are read from when
    that is not this checkout — its bound branch's ref — and ``None`` for an arc read from this
    checkout: one that is closed, has no branch left, or whose branch is the one checked out — and
    every arc where no ref holds one (``_ref_holding_its_entries``)."""
    here = sorted(entry.name for entry in arcs_folder.iterdir() if entry.is_dir()) if arcs_folder.is_dir() else []
    try:
        scan, refs = _scan_and_refs(git, arcs_folder, memo, on_refs=refs_hold_arcs)
        current = git.current_branch()
    except (subprocess.CalledProcessError, FileNotFoundError):
        return [(name, None) for name in here]  # no repository: this checkout is all there is
    local = [ref[len(HEADS):] for ref in refs if ref.startswith(HEADS)]
    found: List[Tuple[str, Optional[str]]] = []
    for row in arc_rows(scan, local, git.contains):
        name, meta = row.shown.name, row.shown.meta
        ref = _ref_holding_its_entries(meta, refs, current, refs_hold_arcs=refs_hold_arcs)
        if ref is not None or name in here:
            found.append((name, ref))
    listed = {name for name, _ in found}
    return found + [(name, None) for name in here if name not in listed]  # a folder with no readable record


def _ref_holding_its_entries(meta, refs: List[str], current: Optional[str], *, refs_hold_arcs: bool) -> Optional[str]:
    """The ref an arc's entries are read from, or ``None`` for this checkout — the folder. In-repo an OPEN
    arc bound to another branch is read from that branch's ref: its newest entries are there."""
    # NOT chosen where no ref holds an arc (an external root, AB-D25): the arc's branch is a PROJECT branch
    # and holds no entry — every arc's entries are in the store's one folder, whatever branch is checked out.
    if not refs_hold_arcs:
        return None
    return _branch_ref(refs, meta.branch) if meta.status == "open" and meta.branch != current else None


def _newest(names: List[str], count: int) -> List[str]:
    """The ``count`` entry files with the highest NUMBERS among ``names``."""
    entries = sorted(((number_of(name), name) for name in names if name.endswith(".md") and number_of(name)),
                     reverse=True)
    return [name for _, name in entries[:count]]


def _newest_here(folders: List[Path], count: int) -> List[Tuple[str, str]]:
    """``(what to call it, text)`` for the newest entries of each folder of this checkout."""
    texts = []
    for folder in folders:
        names = [path.name for path in folder.iterdir() if path.is_file()] if folder.is_dir() else []
        for name in _newest(names, count):
            try:
                texts.append((str(folder / name), fileio.read_text(folder / name)))
            except UnicodeDecodeError:
                texts.append((str(folder / name), ""))  # no frontmatter: said as unreadable
    return texts


def _newest_on_refs(git: SubprocessGit, folders: List[Tuple[str, Path]], count: int) -> List[Tuple[str, str]]:
    """The same for folders on refs: one batch to list them all, one to read every entry."""
    if not folders:
        return []
    wanted = [(ref, folder / name) for (ref, folder), names in zip(folders, git.files_in(folders))
              for name in _newest(names, count)]
    specs = [f"{ref}:{git._pathspecs([path])[0]}" for ref, path in wanted]
    texts = []
    for spec, answer in zip(specs, git.read_objects(specs)):
        if answer is not None:
            texts.append((spec, answer[2].decode(fileio.ENCODING, errors="replace")))
    return texts


def _session_line(entry: Entry) -> str:
    return f"- {entry.written.date().isoformat()} {entry.handle} — {entry.title}: {' '.join(entry.summary.split())}"
