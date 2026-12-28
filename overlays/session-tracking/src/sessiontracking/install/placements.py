"""What goes where — THE one answer for ``st-tracking install``, its dry run and its check (step 4.1; contract 3.2).

``placements(profile, harnesses, level, folders)`` takes the profile, the harnesses, the level and the folders and
returns every placement: what is placed (its kind and the asset it comes from), at which path, for which harnesses.
Install, ``--dry-run`` and ``--check`` all start from it; none computes a path of its own.

- the rules block — into the rules files ``reads.rules_plan`` answers (every file a harness reads that holds the
  block, else one; review 4.1-2 C, H2): they are an argument, since which they are asks the disk;
- the skills — ``SKILLS``, each ``skills/<name>/SKILL.md``, into each harness's skills folder at home (level
  ``user``; ``harnesses.home_skills_folder``) or below the repository (level ``project``);
- for ``in-repo`` in a checkout that holds no register (``Folders.new_tracking``): the new ``.tracking/`` folder's
  ``.gitignore``, the starter's files, and **the register last** — the register is what makes the folder the
  tracking root, so a run stopped before it leaves the checkout as it was.

**Two placements that are one file are one placement**, by identity (``roots.folder_identity``, the comparison
``roots.same_folder`` makes), never by spelling: a ``CLAUDE.md`` that is a link to ``AGENTS.md``, a home folder that
is the repository. The one placement names every harness it serves. Identity asks the disk, so the function takes
it as an argument; everything else here is pure.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from pathlib import Path
from typing import Callable, Mapping, Optional, Sequence, Tuple

from sessiontracking.install.harnesses import Harness, home_skills_folder, skills_folder
from sessiontracking.roots import folder_identity
from sessiontracking.store.starter import STARTER_FILES

IN_REPO, ZERO_FOOTPRINT = "in-repo", "zero-footprint"
PROFILES = (IN_REPO, ZERO_FOOTPRINT)
USER, PROJECT = "user", "project"
LEVELS = (USER, PROJECT)

#: The kinds of placement.
RULES, SKILL, IGNORE, STARTER, REGISTER = "rules", "skill", "ignore", "starter", "register"
#: The skills the package installs, by name — an explicit list: a stray folder in the assets is never one.
SKILLS = ("session-handoff", "session-resume")
#: The assets, as paths below the package's ``assets/`` folder.
RULES_ASSET = "rules/session-rules.md"
SKILL_FILE = "SKILL.md"
#: The starter's register, as ``STARTER_FILES`` names it; it is placed last.
REGISTER_FILE = "handoff/registry.yaml"
IGNORE_FILE = ".gitignore"


@dataclass(frozen=True)
class Folders:
    """The folders a placement hangs off."""
    home: Path
    #: Each harness's configuration folder its variable names (``$CODEX_HOME``, ``$CLAUDE_CONFIG_DIR``), by harness
    #: name; a harness whose variable is not set is not in it.
    configured: Mapping[str, Path]
    #: The repository's top; ``None`` outside any repository.
    project: Optional[Path]
    #: The ``.tracking/`` folder an in-repo install creates; ``None`` when the checkout already holds a register.
    new_tracking: Optional[Path] = None


@dataclass(frozen=True)
class Placement:
    """One file the install writes: its kind, the asset it comes from (``None`` for the ``.gitignore``), its path,
    and the harnesses it serves (empty for the tracking folder's files)."""
    kind: str
    asset: Optional[str]
    path: Path
    harnesses: Tuple[str, ...] = ()
    #: For a rules file the install makes: what it starts with (H3's ``@AGENTS.md``), and whether the block follows.
    start: str = ""
    gets_block: bool = True


def placements(profile: str, harnesses: Sequence[Harness], level: str, folders: Folders, rules: Sequence[Placement],
               *, identity: Callable[[Path], object] = folder_identity) -> Tuple[Placement, ...]:
    """Every placement of an install with these choices, in the order they are written: the rules (``rules``, as
    ``reads.rules_plan`` answers them), the skills, then the new tracking folder's files with its register last. Two
    that ``identity`` calls one file are one."""
    every = tuple(rules) + _skill_placements(harnesses, level, folders) + _tracking_placements(profile, folders)
    return _merged_by_identity(every, identity)


def _skill_placements(harnesses: Sequence[Harness], level: str, folders: Folders) -> Tuple[Placement, ...]:
    """One placement per harness and skill, at home (level user) or below the repository (project)."""
    return tuple(Placement(SKILL, skill_asset(name), skills_folder_at(harness, level, folders) / name / SKILL_FILE,
                           (harness.name,)) for harness in harnesses for name in SKILLS)


def skills_folder_at(harness: Harness, level: str, folders: Folders) -> Path:
    """Where ``harness``'s skills go at ``level``."""
    if level == USER:
        return home_skills_folder(harness, folders.home, folders.configured)
    return skills_folder(harness, folders.project)



def _tracking_placements(profile: str, folders: Folders) -> Tuple[Placement, ...]:
    """The new tracking folder's files, or none."""
    if profile != IN_REPO or folders.new_tracking is None:
        return ()
    return tracking_folder_files(folders.new_tracking)


def tracking_folder_files(tracking: Path) -> Tuple[Placement, ...]:
    """THE files an in-repo install places in the tracking folder ``tracking`` — its ``.gitignore``, the starter's
    files, the register last — whether this run places them or an earlier one did (``next`` asks git of them)."""
    starter = tuple(Placement(STARTER, starter_asset(name), tracking.joinpath(*name.split("/")))
                    for name in STARTER_FILES if name != REGISTER_FILE)
    register = Placement(REGISTER, starter_asset(REGISTER_FILE), tracking.joinpath(*REGISTER_FILE.split("/")))
    return (Placement(IGNORE, None, tracking / IGNORE_FILE), *starter, register)


def _merged_by_identity(every: Sequence[Placement], identity: Callable[[Path], object]) -> Tuple[Placement, ...]:
    """``every`` with each placement whose path is a file already named merged into the first: it keeps its
    position and takes the later one's harnesses, in order."""
    merged = {}
    for placement in every:
        key = identity(placement.path)
        first = merged.get(key)
        merged[key] = placement if first is None else replace(first, harnesses=tuple(
            dict.fromkeys(first.harnesses + placement.harnesses)))
    return tuple(merged.values())


def skill_asset(name: str) -> str:
    """The asset of skill ``name``."""
    return f"skills/{name}/{SKILL_FILE}"


def starter_asset(name: str) -> str:
    """The asset of the starter's file ``name``."""
    return f"starter/{name}"
