"""Where an external tracking store's parts are, and what a folder on disk is (session-arcs step 3.1;
ARC-D9, ARC-D16, AB-D25). Pure: nothing here runs git or writes a file.

An external store is a FOLDER (``--external``, possibly synced) that is its own git repository whose
git DATA lives elsewhere, on a local disk: ``git init --separate-git-dir=<data> <folder>`` leaves only
a one-line pointer FILE named ``.git`` in the folder — ``gitdir: <data path>`` (ARC-D16). The data
holds no path back to the folder (``core.worktree`` stays unset), so the folder can move.

- ``default_git_data`` — where the data goes unless ``--git-data`` says otherwise:
  ``<data home>/session-tracking/<repo>.git``; the data home is ``%LOCALAPPDATA%`` on native Windows
  (``~/AppData/Local`` when that is unset or empty) and ``~/.local/share`` elsewhere. ``AppData\\Local``
  is outside OneDrive's folder backup (ARC-D16 (2)).
- ``repo_name`` — ``<repo>``: the MAIN work tree's folder name, read off git's COMMON dir, so every
  linked worktree of a clone gives the same answer (AB-D25).
- ``read_gitdir_file`` — the pointer file a folder's ``.git`` is, or ``None`` when it is not one.
- ``missing_git_data`` — the git data a store's pointer names, when that data is GONE (3.2's case:
  "tracking history missing at …"); ``None`` otherwise. ``history_missing_message`` is that sentence.
- ``classify_folder`` — which of the states ``init`` distinguishes a folder is in.
"""

from __future__ import annotations

import enum
import os
import stat
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping, Optional, Tuple

DATA_FOLDER = "session-tracking"
DOT_GIT = ".git"
GITDIR_PREFIX = "gitdir: "


@dataclass(frozen=True)
class GitdirFile:
    """A folder's ``.git`` pointer file: its one line as written, and the git data it names —
    absolute; a relative ``gitdir:`` value is joined to the folder holding the file."""
    line: str
    target: Path


def data_home(*, os_name: str, environ: Mapping[str, str], home: Path) -> Path:
    """The per-user folder for application data on this platform — see the module doc."""
    if os_name == "nt":
        local_app_data = environ.get("LOCALAPPDATA")
        if local_app_data and local_app_data.strip():
            return Path(local_app_data)
        return home / "AppData" / "Local"
    else:
        return home / ".local" / "share"


def default_git_data(repo: str, *, os_name: str = os.name, environ: Mapping[str, str] = os.environ,
                     home: Optional[Path] = None) -> Path:
    """``<data home>/session-tracking/<repo>.git`` — where a store's git data goes by default."""
    home = Path.home() if home is None else home
    return data_home(os_name=os_name, environ=environ, home=home) / DATA_FOLDER / f"{repo}.git"


def repo_name(common_dir: Path) -> str:
    """``<repo>`` for the clone whose git common dir is ``common_dir`` — see the module doc. A common
    dir named ``.git`` sits in the main work tree; any other (a bare ``proj.git``, a submodule's
    ``.git/modules/foo``) is named after itself, minus one trailing ``.git``."""
    if common_dir.name == DOT_GIT:
        return common_dir.parent.name
    return common_dir.name.removesuffix(".git")


def read_gitdir_file(dot_git: Path) -> Optional[GitdirFile]:
    """The pointer file at ``dot_git``, or ``None`` when ``dot_git`` is absent, a directory, a symlink,
    unreadable, or not exactly one ``gitdir: <path>`` line. Never raises on what the file holds."""
    try:
        st = os.lstat(dot_git)
    except OSError:
        return None
    if not stat.S_ISREG(st.st_mode):
        return None
    try:
        text = dot_git.read_bytes().decode("utf-8")
    except (OSError, UnicodeDecodeError):
        return None
    lines = text.splitlines()
    if len(lines) != 1 or not lines[0].startswith(GITDIR_PREFIX):
        return None
    line = lines[0].rstrip()
    target_str = line[len(GITDIR_PREFIX):].strip()
    if not target_str:
        return None
    target = Path(target_str)
    return GitdirFile(line=line, target=target if target.is_absolute() else dot_git.parent / target)


class FolderKind(enum.Enum):
    """What a folder named as a tracking store is, as far as ``init`` is concerned."""
    ABSENT = "absent"
    EMPTY = "an empty folder"
    NOT_A_FOLDER = "not a folder"
    REPOSITORY = "a git repository with its git data inside it"
    STORE = "a tracking store whose git data is there"
    STORE_DATA_GONE = "a tracking store whose git data is gone"
    UNREADABLE_POINTER = "a folder whose .git is a file but no gitdir pointer"
    FOREIGN = "a non-empty folder that is no tracking store"


@dataclass(frozen=True)
class Folder:
    """A folder and its kind. ``pointer`` is set for the two store kinds; ``entries`` (sorted names)
    for a FOREIGN folder."""
    path: Path
    kind: FolderKind
    pointer: Optional[GitdirFile] = None
    entries: Tuple[str, ...] = ()


def missing_git_data(folder: Path) -> Optional[Path]:
    """The git data ``folder``'s pointer file names, when that path does not exist; ``None`` when the
    data is there or ``folder`` is no store. 3.2's "tracking history missing at <this>" check.
    "Gone" is "no such path": a path that exists but git will not take is a different failure."""
    pointer = read_gitdir_file(folder / DOT_GIT)
    if pointer is None or _exists(pointer.target):
        return None
    return pointer.target


def history_missing_message(folder: Path, git_data: Path) -> str:
    """ARC-D16's sentence for a store whose git data is gone — never git's bare "not a git
    repository". ``init`` says it now; 3.2 makes the other commands say it."""
    return (f"tracking history missing at {git_data}: {folder / DOT_GIT} names that git data, and it is "
            f"gone. The files in {folder} are intact: restore that folder (from a backup, or move it back), "
            f'or start a fresh history over the files with `st-tracking init --external "{folder}" '
            f"--fresh-history`.")


def classify_folder(folder: Path) -> Folder:
    """Which ``FolderKind`` ``folder`` is. A store's data counts as there when its path exists;
    whether git accepts it is the caller's question (it runs git, this module does not)."""
    if not _exists(folder):
        return Folder(folder, FolderKind.ABSENT)
    if not folder.is_dir():
        return Folder(folder, FolderKind.NOT_A_FOLDER)
    dot_git = folder / DOT_GIT
    if dot_git.is_dir() and not dot_git.is_symlink():
        return Folder(folder, FolderKind.REPOSITORY)
    if _exists(dot_git):
        return _classify_pointer(folder, read_gitdir_file(dot_git))
    entries = tuple(sorted(entry.name for entry in folder.iterdir()))
    return Folder(folder, FolderKind.FOREIGN, entries=entries) if entries else Folder(folder, FolderKind.EMPTY)


def _classify_pointer(folder: Path, pointer: Optional[GitdirFile]) -> Folder:
    if pointer is None:
        return Folder(folder, FolderKind.UNREADABLE_POINTER)
    if missing_git_data(folder) is not None:
        return Folder(folder, FolderKind.STORE_DATA_GONE, pointer=pointer)
    return Folder(folder, FolderKind.STORE, pointer=pointer)


def _exists(path: Path) -> bool:
    """Whether anything is at ``path`` — a dangling symlink included (``Path.exists`` says no)."""
    try:
        os.lstat(path)
    except OSError:
        return False
    return True
