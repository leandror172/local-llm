"""What an in-repo install finds in the checkout's tracking folders, and what it refuses (step 4.1; contract 3.3,
3.4; AB-D34 (1), (4)).

- a repository on the v11 layout — a schema-1 register under ``.claude/`` — is the overlay installer's: refused,
  naming it (AB-D34 (4): a v11 repository keeps today's installer until it migrates);
- a schema-1 register under ``.tracking/`` — refused in AB-D10's own words (``roots.check_v1_register_fits``);
- a register that cannot be read — refused in the loader's words (Claude's choice: its schema decides the two
  refusals above, so an install cannot go on without it);
- a setting (``git config sessiontracking.root`` or ``$SESSION_TRACKING_ROOT``) that names a folder of the repository
  holding no register — refused (A1): nothing would read a new ``.tracking/``;
- another branch of the clone that holds ``.tracking/handoff/registry.yaml`` — refused, naming it (Q2);
- a new ``.tracking/`` git would ignore — refused, naming the rule (A5);
- v11 tracking files (``.claude/session-log.md`` or ``session-context.md``) and no register — refused: a new
  ``.tracking/`` beside them would leave them unread without a word;
- a ``.tracking/`` with no register that holds anything but the starter's own files, by path and bytes — refused,
  naming them. What an install that stopped before its register leaves (the ``.gitignore``, the starter's files,
  the ``handoff/`` folder, a ``*.st-tmp`` of a write cut off) is the install's own: the same command completes it.

``new_tracking_folder`` answers where a checkout with no register gets its ``.tracking/``, after those refusals.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Dict, List, Mapping, Optional

from sessiontracking.fileio import TMP_SUFFIX
from sessiontracking.install.repository import branches_holding
from sessiontracking.register import RegistryError, load_register
from sessiontracking.register.schema import Register
from sessiontracking.roots import (
    DEFAULT_DIRNAME, REGISTER, TRACKING_DIRNAME, RootError, Roots, check_v1_register_fits,
)
from sessiontracking.store.init import IGNORE_LINES
from sessiontracking.store.starter import starter_files

V11_TRACKING_FILES = ("session-log.md", "session-context.md")
OVERLAY_INSTALLER = "overlays/install-overlay.py session-tracking"
SHOWN = 5


class LayoutRefusal(Exception):
    """The checkout's tracking is not what ``st-tracking install`` serves; the message names the file."""


def ignore_bytes() -> bytes:
    """The new tracking folder's ``.gitignore``: the lines a store's has (``store/init.py``'s one constant)."""
    return "".join(f"{line}\n" for line in IGNORE_LINES).encode("utf-8")


def the_tracking_folders_own_files() -> Dict[str, bytes]:
    """Every file an in-repo install puts into a new ``.tracking/``, by its path there, with its bytes."""
    return {".gitignore": ignore_bytes(), **starter_files()}


def refuse_a_register_it_does_not_serve(roots: Roots) -> Register:
    """The three refusals of a register that is there (module doc); else the register, loaded."""
    try:
        register = load_register(roots.registry, schemas=(1, 2))
    except RegistryError as exc:
        raise LayoutRefusal(f"{roots.registry} cannot be read as a register ({exc}); the install cannot tell what "
                            f"this checkout's tracking is. Mend it and run again.") from exc
    if register.version == 1 and roots.is_default:
        raise LayoutRefusal(f"{roots.registry} is a schema-1 register: this repository is on the v11 layout, which "
                            f"the overlay installer serves ({OVERLAY_INSTALLER}) until the repository migrates; "
                            f"st-tracking install writes the schema-2 layout only.")
    try:
        check_v1_register_fits(roots, register)
    except RootError as exc:
        raise LayoutRefusal(str(exc)) from exc
    return register


def refuse_a_register_on_another_branch(project: Path) -> None:
    """Another branch of this clone — local or remote-tracking; the checked-out one aside — already holds
    ``.tracking/handoff/registry.yaml`` (Q2, ruled by the user 2026-12-16): a second ``.tracking/`` begun here would
    meet that one only as a merge conflict. Refused, naming the branch; the remedy is to merge it here — so a branch
    nobody means to merge cannot be installed on."""
    held = branches_holding(project, Roots(project, project / TRACKING_DIRNAME).registry)
    if held:
        shown = ", ".join(held[:SHOWN]) + (", …" if len(held) > SHOWN else "")
        raise LayoutRefusal(f"{shown} {'holds' if len(held) == 1 else 'hold'} {TRACKING_DIRNAME}/{REGISTER}: another "
                            f"branch of this clone already tracks in {TRACKING_DIRNAME}/, and one begun here would meet "
                            f"it only as a conflict when they merge. Merge {held[0]} into this branch, then run again.")


def refuse_an_ignored_tracking_folder(new_tracking: Optional[Path], ignored: Mapping[Path, str]) -> None:
    """A new ``.tracking/`` — or a folder of it, ``handoff/``, which holds the register — that git would ignore
    (review 4.1-2 A5; H11 (b)): an in-repo tracking folder git cannot commit serves nobody — another clone or work tree
    would never see it. Refused, naming the folder, the rule and its file."""
    hidden = [path for path in ignored if new_tracking is not None and (path == new_tracking or new_tracking in
                                                                         path.parents)]
    if hidden:
        name = hidden[0].relative_to(new_tracking.parent).as_posix()
        raise LayoutRefusal(f"git ignores {name}/ ({ignored[hidden[0]]}): an in-repo tracking folder git cannot "
                            f"commit serves nobody — another clone or work tree would never see it. Change that rule "
                            f"and run again.")


def refuse_a_named_root_with_no_register(roots: Optional[Roots], holds: bool) -> None:
    """A setting that names a folder of the repository as the tracking root, where no register is: every command
    reads that folder while the setting stands, so a new ``.tracking/`` would be read by nothing, and a check would
    find nothing to check (review 4.1-2 A1) — refused under either profile."""
    if roots is not None and roots.source is not None and not roots.is_external and not holds:
        raise LayoutRefusal(f"{roots.tracking} is the tracking root, named by {roots.source}, and holds no register: "
                            f"a new {TRACKING_DIRNAME}/ would be read by nothing while that setting stands. Remove "
                            f"the setting, or name a folder that holds a register, and run again.")


def new_tracking_folder(project: Path) -> Path:
    """The ``.tracking/`` an in-repo install creates in a checkout with no register — after refusing v11 tracking
    files beside it and a folder that holds anything but the install's own files."""
    _refuse_v11_tracking_files(project)
    tracking = project / TRACKING_DIRNAME
    _refuse_a_foreign_tracking_folder(tracking)
    return tracking


def _refuse_v11_tracking_files(project: Path) -> None:
    found = [project / DEFAULT_DIRNAME / name for name in V11_TRACKING_FILES
             if os.path.lexists(project / DEFAULT_DIRNAME / name)]
    if found:
        raise LayoutRefusal(f"{found[0]} is a v11 tracking file, and this checkout holds no register: a new "
                            f"{TRACKING_DIRNAME}/ beside it would leave it unread. The overlay installer serves a v11 "
                            f"repository ({OVERLAY_INSTALLER}); move the file out to start anew.")


def _refuse_a_foreign_tracking_folder(tracking: Path) -> None:
    if tracking.is_symlink():
        raise LayoutRefusal(f"{tracking} is a symbolic link: the install makes {TRACKING_DIRNAME}/ a folder of this "
                            f"checkout and writes through no link into another. Move it out and run again.")
    if not tracking.is_dir():
        return   # absent; a file is refused at its placement
    foreign = _entries_not_the_installs(tracking, the_tracking_folders_own_files())
    if foreign:
        shown = ", ".join(foreign[:SHOWN]) + (", …" if len(foreign) > SHOWN else "")
        raise LayoutRefusal(f"{tracking} holds no register and holds what is not the install's own ({shown}): the "
                            f"install completes a {TRACKING_DIRNAME}/ it began and takes nothing else for its own. "
                            f"Move them out and run again.")


def _entries_not_the_installs(tracking: Path, own: Dict[str, bytes]) -> List[str]:
    """Every entry below ``tracking`` that is not one of ``own`` with its bytes, nor a folder holding one, nor a
    ``*.st-tmp`` — what a write cut off leaves (``fileio.write_bytes``), which the folder's ``.gitignore`` ignores."""
    folders = {parent.as_posix() for name in own for parent in Path(name).parents if parent != Path(".")}
    foreign = []
    for path in sorted(tracking.rglob("*")):
        name = path.relative_to(tracking).as_posix()
        if not name.endswith(TMP_SUFFIX) and not _is_the_installs(path, own.get(name), name in folders):
            foreign.append(name)
    return foreign


def _is_the_installs(path: Path, wanted: Optional[bytes], is_its_folder: bool) -> bool:
    if path.is_symlink():
        return False
    if path.is_dir():
        return is_its_folder
    try:
        return wanted is not None and path.read_bytes() == wanted
    except OSError:
        return False   # a file that cannot be read is no file of the install's
