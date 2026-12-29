"""Conflicted copies: what one is, which there are, whom they stop, and what is said of them (session-arcs
step 3.3; ARC-D10, AB-D25 (3), AB-D28).

A sync tool (OneDrive, Dropbox, Syncthing) that meets two versions of one file keeps BOTH: ``context.md`` and,
beside it, ``context-LAPTOP.md``. Nothing fails, and one side's text is lost from then on. So the commands that
write tracking files refuse such a copy of a file they use, and ``st-resume`` says it is there.

**The shape, not the tool** (``is_copy_name``): an OWNED file's stem, a separator, at least one more character,
the same extension. An unrelated ``notes.md`` matches nothing and is never touched.

**The owned files** (``owned_files``) are the ones the pipeline WRITES: every role's file, each arc's
``arc.yaml``, the session entries and ``sessions/LATEST`` — not ``registry.yaml`` or ``resume.yaml``, which it
only reads. An owned file is never itself a copy (a role may own ``tasks-archive.md`` beside ``tasks.md``),
except among entries: a copied entry carries its number too. Of several owned files a name may be a copy of, the
longest name that is no conflicted copy itself is the original.

**A file git tracks is no copy** (AB-D28 (2)): someone committed it on purpose. git is asked only when a name
matches, once per call, in the tracking root — the repository the tracking files are in, in both layouts; a file
outside that repository, which its index does not name, is not tracked by it. What git cannot answer is raised
(``CopiesUnknown``), never read as "untracked". **A folder that cannot be listed shows no copy**, and hides none
elsewhere: with nothing seen, every command goes on as it did before this check.

**Whom a copy stops** is ONE rule, ``partition``: a copy refuses a command that uses the file it is a copy of.
A command says what it uses — whole owners (``owners_a_handoff_uses``, ``owner_of_arc``) or single files. Every
other copy is a warning. **An arc is its folder, however a command spells it**: on a case-insensitive disk
``--arc Alpha`` is the folder ``alpha`` (``_the_one_that_is``). The two sentences (``refusal_sentence``,
``warning_sentence``) are written here alone, and never tell an agent to delete anything: only the user knows
which version is right.

Register schema 2 only: the two finders answer "none" for a schema-1 register, so no caller asks which it is.
Nothing here writes.
"""

from __future__ import annotations

import os
import subprocess
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path, PurePath
from typing import Collection, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

from sessiontracking import fileio
from sessiontracking.entry import LATEST, number_of
from sessiontracking.handoff.gitio import SubprocessGit
from sessiontracking.handoff.tasks import arcs_on_disk
from sessiontracking.register import (
    Register, RegistryError, arc_metadata_file, arc_sessions_folder, instantiate, shared_sessions_folder,
)
from sessiontracking.roots import same_folder

#: What a sync tool puts between a file's stem and what it adds to the name (AB-D28 (1)).
SEPARATORS = " -_.("
#: How many copies a sentence names before it only counts the rest.
NAMED_AT_MOST = 3


class CopiesUnknown(Exception):
    """Which conflicted copies there are could not be told: git could not say whether a file that looks like one
    is tracked."""


@dataclass(frozen=True, order=True)
class Owner:
    """Whose an owned file is. Ordered as copies are reported: shared, the no-arc sessions', then the arcs by
    name. (A kind beside the name: an arc's folder may be called ``shared``.)"""

    rank: int
    arc: str = ""

    def __str__(self) -> str:
        return {0: "shared", 1: "the sessions outside any arc"}.get(self.rank, f"arc '{_printable(self.arc)}'")


SHARED, NO_ARC_SESSIONS = Owner(0), Owner(1)


def arc_owner(name: str) -> Owner:
    """The owner of every file of the arc whose folder is ``name``."""
    return Owner(2, name)


@dataclass(frozen=True)
class OwnedFile:
    """A file the pipeline writes; it may not exist yet. ``is_entry``: one session's entry."""

    path: Path
    owner: Owner
    is_entry: bool = False


@dataclass(frozen=True)
class ConflictedCopy:
    """``path`` looks like a sync tool's copy of the owned file ``original``, which is ``owner``'s."""

    path: Path
    original: Path
    owner: Owner


@dataclass(frozen=True)
class _LookAlike:
    """The file ``path``, named as a copy of each of ``originals`` — owned files beside it — tracked or not."""

    path: Path
    originals: Tuple[OwnedFile, ...]


# ---- the shape of a copy's name ----------------------------------------------------------------------

def is_copy_name(name: str, owned: str) -> bool:
    """Whether the file name ``name`` is ``owned``'s stem, a separator, at least one more character, and
    ``owned``'s extension. Case counts. The engine's own temporary file is never a copy."""
    stem, extension = _stem_and_extension(owned)
    if name.endswith(fileio.TMP_SUFFIX) or not (name.startswith(stem) and name.endswith(extension)):
        return False
    inserted = name[len(stem):len(name) - len(extension)]
    return len(inserted) >= 2 and inserted[0] in SEPARATORS


@lru_cache(maxsize=None)
def _stem_and_extension(owned: str) -> Tuple[str, str]:
    """An owned file's name in its two parts — split once, however many names are compared with it."""
    return PurePath(owned).stem, PurePath(owned).suffix


# ---- the owned files ---------------------------------------------------------------------------------

def owned_files(root: Path, loaded: Register) -> List[OwnedFile]:
    """Every file the pipeline writes below the tracking root ``root``: the shared roles', the no-arc
    sessions', then each arc's by name. ``loaded`` is the register AS LOADED. A role's file, ``LATEST`` and an
    ``arc.yaml`` are owned whether or not they exist; an entry is one that does."""
    arcs = [owned for arc in _arc_names(root, loaded) for owned in _arc_files(root, loaded, arc)]
    return [*_role_files(root, loaded, "shared", SHARED), *_no_arc_session_files(root, loaded), *arcs]


def _role_files(root: Path, register: Register, scope: str, owner: Owner) -> List[OwnedFile]:
    return [OwnedFile(root / role["file"], owner) for role in register.values() if role["scope"] == scope]


def _no_arc_session_files(root: Path, loaded: Register) -> List[OwnedFile]:
    sessions = root / shared_sessions_folder(loaded)
    return [OwnedFile(sessions / LATEST, NO_ARC_SESSIONS), *_entries(sessions, NO_ARC_SESSIONS)]


def _arc_names(root: Path, loaded: Register) -> List[str]:
    """The arcs' folder names (``handoff.tasks.arcs_on_disk``); none when their folder cannot be listed."""
    try:
        return arcs_on_disk(root, loaded)
    except OSError:
        return []


def _arc_files(root: Path, loaded: Register, arc: str) -> List[OwnedFile]:
    """The files of the arc whose folder is ``arc``; none for a folder whose name cannot be an arc's."""
    try:
        own = instantiate(loaded, arc)
    except RegistryError:
        return []
    owner = arc_owner(arc)
    return [*_role_files(root, own, "arc", owner), OwnedFile(root / arc_metadata_file(own, arc), owner),
            *_entries(root / arc_sessions_folder(own, arc), owner)]


def _entries(sessions: Path, owner: Owner) -> List[OwnedFile]:
    """The session entries in ``sessions``: its files whose name starts with an entry number."""
    return [OwnedFile(sessions / name, owner, is_entry=True) for name in _file_names(sessions)
            if number_of(name) is not None]


def _file_names(folder: Path) -> List[str]:
    """The names of the files directly inside ``folder``, sorted; none when there is no such folder, or it
    cannot be listed."""
    try:
        with os.scandir(folder) as listing:
            return sorted(entry.name for entry in listing if _is_a_file(entry))
    except OSError:
        return []


def _is_a_file(entry: os.DirEntry) -> bool:
    """As ``Path.is_file`` answers, but the disk is asked only about a symlink: the listing itself says what the rest
    are, and one question per entry is felt on a Windows folder under WSL."""
    return entry.is_file(follow_symlinks=False) or (entry.is_symlink() and os.path.isfile(entry.path))


# ---- which copies there are --------------------------------------------------------------------------

def conflicted_copies(root: Path, loaded: Register) -> List[ConflictedCopy]:
    """Every conflicted copy below the tracking root ``root`` that git does not track: of the shared files,
    then in ``sessions/``, then the arcs' by name — by path inside each. Raises ``CopiesUnknown``."""
    return _untracked(root, _every_look_alike(root, loaded))


def copies_beside(root: Path, loaded: Register, original: Path) -> List[ConflictedCopy]:
    """The conflicted copies of the ONE owned file ``original``, however its path below ``root`` is spelled, that
    git does not track, by path. git is not asked about another file's. Raises ``CopiesUnknown``."""
    look_alikes = _every_look_alike(root, loaded)
    owned = _the_one_that_is(original, [file.path for found in look_alikes for file in found.originals])
    beside = [found for found in look_alikes if owned in [file.path for file in found.originals]]
    return [copy for copy in _untracked(root, beside) if copy.original == owned]


def _every_look_alike(root: Path, loaded: Register) -> List[_LookAlike]:
    """The look-alikes beside every owned file, folder by folder. None under register schema 1: the check is
    schema 2's (AB-D25 (3)), and this is the one place that says so."""
    if loaded.version == 1:
        return []
    folders = _by_folder(owned_files(root, loaded))
    return [found for folder in sorted(folders) for found in _look_alikes(folder, folders[folder])]


def _by_folder(owned: Iterable[OwnedFile]) -> Dict[Path, List[OwnedFile]]:
    folders: Dict[Path, List[OwnedFile]] = {}
    for file in owned:
        folders.setdefault(file.path.parent, []).append(file)
    return folders


def _look_alikes(folder: Path, owned: Sequence[OwnedFile]) -> List[_LookAlike]:
    """The files in ``folder`` named as a copy of one of ``owned``, the owned files there. A file owned by name is
    none; an entry's name may be one."""
    singles = [file for file in owned if not file.is_entry]
    entries = _by_leading_digits(file for file in owned if file.is_entry)
    owned_by_name = {file.path.name for file in singles}
    found = [_LookAlike(folder / name, _originals_of(name, singles, entries))
             for name in _file_names(folder) if name not in owned_by_name]
    return [each for each in found if each.originals]


def _originals_of(name: str, singles: Sequence[OwnedFile],
                  entries: Mapping[str, List[OwnedFile]]) -> Tuple[OwnedFile, ...]:
    """Every owned file ``name`` is a copy of. Compared with the entries that carry its number alone: a folder holds
    an entry per session."""
    return tuple(file for file in (*singles, *entries.get(_leading_digits(name), ()))
                 if is_copy_name(name, file.path.name))


def _by_leading_digits(entries: Iterable[OwnedFile]) -> Dict[str, List[OwnedFile]]:
    grouped: Dict[str, List[OwnedFile]] = {}
    for file in entries:
        grouped.setdefault(_leading_digits(file.path.name), []).append(file)
    return grouped


def _leading_digits(name: str) -> str:
    """The digits ``name`` starts with, as written. (``entry.number_of`` reads no number in ``003 (1).md``, the copy
    of an entry without a title, ``003.md``.)"""
    return name[:len(name) - len(name.lstrip("0123456789"))]


def _untracked(root: Path, look_alikes: List[_LookAlike]) -> List[ConflictedCopy]:
    """The ``look_alikes`` git does not track, as copies. git is not asked about none."""
    if not look_alikes:
        return []
    try:
        tracked = SubprocessGit(root).tracked([found.path for found in look_alikes])
    except (subprocess.CalledProcessError, OSError) as exc:
        raise CopiesUnknown(_unknown_message(_as_copies(look_alikes), exc)) from exc
    return _as_copies([found for found in look_alikes if found.path not in tracked])


def _as_copies(look_alikes: Sequence[_LookAlike]) -> List[ConflictedCopy]:
    """``look_alikes``, every one a copy, each with its original — in the order they are reported."""
    copies = {found.path for found in look_alikes}
    originals = [(found.path, _closest_original(found, copies)) for found in look_alikes]
    return sorted((ConflictedCopy(path, of.path, of.owner) for path, of in originals),
                  key=lambda copy: (copy.owner, copy.path))


def _closest_original(found: _LookAlike, copies: Collection[Path]) -> OwnedFile:
    """The longest name ``found`` may be a copy of that is not itself one of ``copies``: ``003-a.md``, not its copy
    ``003-a-PC.md``, for ``003-a-PC-2.md``. There always is one: what a copy's original is a copy of, the copy is
    a copy of too, so the shortest is nobody's copy."""
    return max((file for file in found.originals if file.path not in copies), key=lambda file: len(file.path.name))


def _the_one_that_is(path: Path, among: Sequence[Path]) -> Optional[Path]:
    """The one of ``among`` that IS ``path``, as ``among`` spells it: the same spelling, else the same file or folder
    on disk (``roots.same_folder``: ``arcs/Alpha`` is ``arcs/alpha`` on a case-insensitive one)."""
    spelled = [each for each in among if each == path]
    return next(iter(spelled), None) or next((each for each in among if same_folder(each, path)), None)


def _unknown_message(copies: Sequence[ConflictedCopy], exc: Exception) -> str:
    said = (getattr(exc, "stderr", None) or str(exc)).strip()
    return (f"git could not say whether a file that looks like a sync tool's conflicted copy is tracked "
            f"({_named(copies, with_owner=False)}): {said}")


# ---- whom a copy stops -------------------------------------------------------------------------------

def partition(copies: Iterable[ConflictedCopy], *, owners: Collection[Owner] = (),
              files: Collection[Path] = ()) -> Tuple[List[ConflictedCopy], List[ConflictedCopy]]:
    """``(the copies that refuse a command, the others)`` for a command that uses every file of ``owners`` and
    the single ``files``: a copy refuses the command that uses its original."""
    refusing, others = [], []
    for copy in copies:
        (refusing if copy.owner in owners or copy.original in files else others).append(copy)
    return refusing, others


def owners_a_handoff_uses(arc: Optional[str], copies: Iterable[ConflictedCopy], root: Path,
                          loaded: Register) -> Tuple[Owner, Owner]:
    """Whose files a handoff uses: the shared ones and its arc's (``owner_of_arc``) — or, outside any arc
    (``None``), those of the sessions outside any arc."""
    return SHARED, (NO_ARC_SESSIONS if arc is None else owner_of_arc(arc, copies, root, loaded))


def owner_of_arc(arc: str, copies: Iterable[ConflictedCopy], root: Path, loaded: Register) -> Owner:
    """The owner ``copies`` give the files of the arc a command calls ``arc``: the one whose folder IS that arc's,
    however ``arc`` spells it. Where no copy is of that arc's files, ``arc`` as given — so the disk is asked only when
    there is a copy."""
    arcs = root / loaded.layout.arcs
    folder = _the_one_that_is(arcs / arc, [arcs / copy.owner.arc for copy in copies if copy.owner.arc])
    return arc_owner(arc if folder is None else folder.name)


# ---- what is said ------------------------------------------------------------------------------------

#: Why nothing is chosen here, and what to do (AB-D28 (f)): the choice is the user's.
WHAT_TO_DO = ("A sync tool keeps both versions of a file it cannot merge, and this command cannot tell which is "
              "right. Ask the user which version is right, put it in the owned file and commit that, then move the "
              "copy out of the folder — or commit the copy itself, when it is a file of the user's own.")


def refusal_sentence(copies: Sequence[ConflictedCopy]) -> str:
    """What a command that stops for ``copies`` says."""
    return f"{_counted(copies)} of the tracking files it uses: {_named(copies, with_owner=False)}. {WHAT_TO_DO}"


def warning_sentence(copies: Sequence[ConflictedCopy]) -> str:
    """What a command that goes on says of ``copies``, and whose files they are."""
    return (f"{_counted(copies)} of tracking files this command does not stop for, but a handoff that uses them "
            f"will: {_named(copies, with_owner=True)}. {WHAT_TO_DO}")


def warnings_of(copies: Sequence[ConflictedCopy]) -> Tuple[str, ...]:
    """``copies`` as a command's warnings: one sentence, or none."""
    return (warning_sentence(copies),) if copies else ()


def _counted(copies: Sequence[ConflictedCopy]) -> str:
    return "1 conflicted copy" if len(copies) == 1 else f"{len(copies)} conflicted copies"


def _named(copies: Sequence[ConflictedCopy], *, with_owner: bool) -> str:
    """Each copy and what it is a copy of — the first ``NAMED_AT_MOST``, then how many more."""
    named = [f"{_shown(copy.path)} is a copy of {_shown(copy.original)}" + (f" ({copy.owner})" if with_owner else "")
             for copy in copies[:NAMED_AT_MOST]]
    more = [f"and {len(copies) - NAMED_AT_MOST} more"] if len(copies) > NAMED_AT_MOST else []
    return "; ".join([*named, *more])


def _shown(path: Path) -> str:
    return _printable(str(path))


def _printable(name: str) -> str:
    """``name`` as any output can print it: the bytes of a name that is not UTF-8 are escaped."""
    return name.encode(fileio.ENCODING, "backslashreplace").decode(fileio.ENCODING)
