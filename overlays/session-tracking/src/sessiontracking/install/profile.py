"""Which profile an install runs under (step 4.1; contract 3.3, ARC-D4).

Not given, it is what the engine finds (``roots.resolve_roots``): an external root a SETTING names
(``names_an_external_root``; a ``.claude`` a link leads out of the repository is no store, N5) → zero-footprint; a
repository → in-repo; outside any repository → zero-footprint, the only one that works there. Given and contradicting
what was found → ``ProfileRefusal``, saying what was found. A profile other than in-repo with a placement in the
repository (its home folder, ``$CODEX_HOME`` or ``$CLAUDE_CONFIG_DIR``, inside it) → ``ProfileRefusal`` too (review
4.1-2 A3).
**Claude's choice:** ``zero-footprint`` given in a repository that holds no register and names no root contradicts
nothing — nothing there is tracked yet — so it is taken. **N7 (the main session's decision):** in-repo found by
default there, while a file at home holds our block → ``ProfileRefusal`` in every mode, naming both ways on;
``--profile in-repo`` given installs.
"""

from __future__ import annotations

import shlex
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping, Optional, Sequence, Tuple

from sessiontracking.install.harnesses import BY_NAME
from sessiontracking.install.placements import IN_REPO, ZERO_FOOTPRINT
from sessiontracking.roots import Roots, relative_parts

NAMED, FOUND = "named", "found"
#: The command's name, as every command line this package prints starts.
INSTALL_COMMAND = "st-tracking install"


class ProfileRefusal(Exception):
    """The profile given contradicts what this checkout holds."""


@dataclass(frozen=True)
class Profile:
    name: str
    #: ``named`` (``--profile``) or ``found``.
    why: str
    #: What the engine found, in one sentence.
    found: str


def decide_profile(given: Optional[str], roots: Optional[Roots], holds_a_register: bool) -> Profile:
    """The profile — see the module doc. ``roots`` is ``None`` outside any repository; ``holds_a_register`` says
    whether its register is a file."""
    found, sentence = _what_the_engine_finds(roots, holds_a_register)
    if given is None:
        return Profile(found, FOUND, sentence)
    if given == found or _nothing_tracked_yet(given, roots, holds_a_register):
        return Profile(given, NAMED, sentence)
    remedy = (f"Run it in a repository, or run without --profile for the {found} profile" if roots is None else
              f"Run without --profile to install the {found} profile")
    raise ProfileRefusal(f"--profile {given} contradicts what was found: {sentence}. {remedy}.")


def refuse_a_home_placement_in_the_repository(profile: Profile, paths: Sequence[Path], project: Optional[Path],
                                               configured: Mapping[str, Path]) -> None:
    """Zero-footprint writes not one byte in the repository (3.3; review 4.1-2 A3): a placement that lies in the
    repository the command runs in — its home folder, or a harness's configured folder (``$CODEX_HOME``,
    ``$CLAUDE_CONFIG_DIR``), is inside it — is refused, naming the path and the variable. "The repository" is the
    project: a home folder that is a repository of its own is not asked."""
    inside = [path for path in paths if project is not None and relative_parts(path, project) is not None]
    if profile.name == IN_REPO or not inside:
        return
    variable = _variable_naming(inside[0], configured)
    raise ProfileRefusal(f"{inside[0]} lies in the repository {project}: the {profile.name} profile writes not one "
                         f"byte there, and ${variable} is inside it. Run with ${variable} outside the repository"
                         f"{', or without --profile' if profile.why == NAMED else ''}.")


def takes_in_repo_by_default(profile: Profile, roots: Optional[Roots], holds_a_register: bool) -> bool:
    """Whether the in-repo profile was taken by DEFAULT: none given, in a repository that holds no register and that
    no setting points anywhere (N7)."""
    return (profile.why == FOUND and profile.name == IN_REPO and roots is not None and roots.source is None
            and not holds_a_register)


def refuse_an_in_repo_default_beside_a_home_block(held_at_home: Sequence[Path], command: str, project: Path) -> None:
    """N7 (the main session's decision, check 4.1-4 V8): an in-repo default while a file at home holds our block is
    refused before any write, in every mode — this machine tracks some project in an external store, and a company's
    repository must not be written on a default. The sentence names the files and both ways on, whole: a store and
    then ``command`` (nothing written in the repository), or ``command`` with ``--profile in-repo``."""
    if not held_at_home:
        return
    init = f"st-tracking init --external <folder> --repo-root {shlex.quote(str(project))}"
    raise ProfileRefusal(
        f"{_files_holding(held_at_home)} the session-tracking rules block: this machine tracks some project in an "
        f"external store, and this repository holds no register and names no store, so no profile is taken by "
        f"default — a repository must not be written on a default. Point this clone at a store, `{init}`, then run "
        f"`{command}` (nothing is written in the repository); or track this repository in-repo: "
        f"`{_with_the_in_repo_profile(command)}`.")


def _files_holding(paths: Sequence[Path]) -> str:
    return f"{', '.join(map(str, paths))} {'holds' if len(paths) == 1 else 'hold'}"


def _with_the_in_repo_profile(command: str) -> str:
    """``command`` — ``st-tracking install`` and its options — with ``--profile in-repo`` right after the command's
    name, where the command lines this package prints put it."""
    return command.replace(INSTALL_COMMAND, f"{INSTALL_COMMAND} --profile {IN_REPO}", 1)


def _variable_naming(path: Path, configured: Mapping[str, Path]) -> str:
    """The variable that named the folder ``path`` lies in: a harness's configured folder's, else ``HOME``."""
    return next((BY_NAME[name].config_variable for name, folder in configured.items()
                 if relative_parts(path, folder) is not None), "HOME")


def names_an_external_root(roots: Roots) -> bool:
    """Whether a SETTING names an external root — THE install's test of "a store" (N5, check 4.1-4 V7): a ``.claude``
    that a link leads out of the repository, with no setting, is an in-repo checkout, never a store."""
    return roots.source is not None and roots.is_external


def _what_the_engine_finds(roots: Optional[Roots], holds_a_register: bool) -> Tuple[str, str]:
    """``(the profile found, the sentence that says why)``."""
    if roots is None:
        return ZERO_FOOTPRINT, "no repository here, so only the home folder can be written"
    if names_an_external_root(roots):
        return ZERO_FOOTPRINT, f"the tracking root is external: {roots.tracking}, named by {roots.source}"
    if holds_a_register:
        return IN_REPO, f"this checkout tracks in-repo: {roots.registry}"
    return IN_REPO, "this checkout holds no register yet"


def _nothing_tracked_yet(given: str, roots: Optional[Roots], holds_a_register: bool) -> bool:
    """Zero-footprint in a repository that tracks nothing: no register, no root named."""
    return given == ZERO_FOOTPRINT and roots is not None and not names_an_external_root(roots) and not holds_a_register
