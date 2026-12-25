"""What the install and the check say of where a harness will not read what was placed — said in ``warnings``, never
refused (the mends after review 4.1-2 C: H9, H10).

- a file written through a link — its own, or a folder's on its way (N4) — at a target outside the profile's ground
  (``written_outside``): the answer names the target beside the path (``written_at``) and says it here (H9, F8);
- Codex reads an ``AGENTS.override.md`` instead of the file that got the block (H10, F3; measured);
- the block ends past the bytes of project docs Codex reads, 32 KiB (H10, F3; measured) — in a repository only: the
  cap is on the project docs;
- the same rules in the home file AND in the repository: read twice (H10, F4) — what the harness reads in the
  repository is ``reads.reads_in_the_repository``'s answer, the shared file it reads on its own included (N2); the
  sentence says what is true of each copy (N3): each of today's text costs the second reading and nothing else; one
  of another text is named, with its version and what brings it up to date;
- a skill at both levels: Codex lists it twice, Claude Code takes the home one (H10, F4; ARC-D14's table).
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Sequence, Tuple

from sessiontracking.install.harnesses import BY_NAME, Harness, home_skills_folder, skills_folder
from sessiontracking.install.placements import IN_REPO, RULES, SKILL, USER, ZERO_FOOTPRINT, Folders
from sessiontracking.install.reads import (
    Read, bytes_or_none, ground_name, harness_reads, in_ground, reads_in_the_repository,
)
from sessiontracking.install.rules import CLOSING
from sessiontracking.install.steps import Step, holds_todays_block
from sessiontracking.roots import same_folder


def written_outside(step: Step, profile: str, folders: Folders) -> bool:
    """Whether ``step`` writes through a link — the file's own, or a folder's on its way (N4) — at a target outside the
    profile's ground: its path is SPELLED below the ground's folders, and where it is written does not lie in the
    ground. By spelling on purpose: the ground's own test (``in_ground``) asks identity, which follows the link."""
    return step.at != step.placement.path and _spelled_in_ground(step.placement.path, profile, folders) \
        and not in_ground(step.at, profile, folders)


def _spelled_in_ground(path: Path, profile: str, folders: Folders) -> bool:
    bases = (folders.project,) if profile == IN_REPO else (folders.home, *folders.configured.values())
    return any(base is not None and path.is_relative_to(base) for base in bases)


def notices(steps: Sequence[Step], harnesses: Sequence[Harness], profile: str, level: str,
            folders: Folders, text: str) -> Tuple[str, ...]:
    """Every sentence of the module doc that is true of this plan, in that order; ``text`` is the package's rules
    text."""
    rules = [step for step in steps if step.placement.kind == RULES]
    return (*(_through_a_link(step, profile) for step in steps if written_outside(step, profile, folders)),
            *(said for step in rules for said in _overridden(step)),
            *(said for step in rules if profile == IN_REPO for said in _past_the_cap(step)),
            *(said for harness in harnesses for said in _at_both_levels(harness, rules, profile, folders, text)),
            *(said for step in steps if step.placement.kind == SKILL for said in _skill_twice(step, level, folders)))


def _through_a_link(step: Step, profile: str) -> str:
    return (f"{step.placement.path} is, or lies below, a link: the install wrote at its target, {step.at}, outside the "
            f"{ground_name(profile)}. Commit it, or keep it, where it lives.")


def _overridden(step: Step) -> Tuple[str, ...]:
    """A harness that reads another file instead, in the folder of the one that got the block."""
    return tuple(f"{BY_NAME[name].name} reads {step.placement.path.parent / BY_NAME[name].override} instead of "
                 f"{step.placement.path}, which holds the block: the session rules are not read there. Move the block "
                 f"into it, or remove it." for name in step.placement.harnesses
                 if BY_NAME[name].override and os.path.lexists(step.placement.path.parent / BY_NAME[name].override))


def _past_the_cap(step: Step) -> Tuple[str, ...]:
    """A harness that reads only so many bytes of project docs, and the block ends past them."""
    data = step.data if step.data is not None else (bytes_or_none(step.at) or b"")
    end = data.find(CLOSING.encode("utf-8")) + len(CLOSING)
    return tuple(f"the session rules block in {step.placement.path} ends at byte {end}, past the "
                 f"{BY_NAME[name].project_doc_bytes} bytes of project docs {name} reads: it never reads the block. "
                 f"Move the block nearer the top of the file." for name in step.placement.harnesses
                 if BY_NAME[name].project_doc_bytes and end > BY_NAME[name].project_doc_bytes)


def _at_both_levels(harness: Harness, rules: Sequence[Step], profile: str, folders: Folders,
                    text: str) -> Tuple[str, ...]:
    """The rules this run places for ``harness`` also held at the other level: read twice (N3)."""
    if folders.project is None:
        return ()
    placed = [step.placement.path for step in rules if harness.name in step.placement.harnesses]
    held = [fact for fact in _read_at_the_other_level(harness, profile, folders) if fact.version is not None
            and not any(same_folder(fact.path, path) for path in placed)]
    if not held or not placed:
        return ()
    return (_read_at_both_levels(harness, placed, held, profile, text),)


def _read_at_the_other_level(harness: Harness, profile: str, folders: Folders) -> Tuple[Read, ...]:
    """What ``harness`` reads at the level this profile does not write: at home for in-repo; in the repository —
    the shared file it reads on its own included (N2) — for zero-footprint."""
    if profile == IN_REPO:
        return harness_reads(harness, ZERO_FOOTPRINT, folders)
    return reads_in_the_repository(harness, folders)


def _read_at_both_levels(harness: Harness, placed: Sequence[Path], held: Sequence[Read], profile: str,
                         text: str) -> str:
    """What is true of each copy (N3): today's text twice costs the second reading alone; a copy of another text is
    named, with its version and what brings it up to date. What this run places is today's text."""
    old = [fact for fact in held if not holds_todays_block(fact.text, fact.path, text)]
    copies = ", ".join(map(str, [*placed, *(fact.path for fact in held)]))
    said = f"{harness.name} reads the session rules at home and in the repository alike: {copies}."
    if not old:
        return f"{said} Each is this package's text: read twice, which costs the second reading and nothing else."
    return " ".join([said, *(f"{fact.path} holds v{fact.version}, not this package's text: "
                             f"{_what_brings_it_up_to_date(harness, profile)}." for fact in old)])


def _what_brings_it_up_to_date(harness: Harness, profile: str) -> str:
    """For a copy at the level this profile does not write: at home, the install run outside any repository; in the
    repository of a zero-footprint run, the user's own hand."""
    if profile == IN_REPO:
        return f"`st-tracking install --harness {harness.name}` run outside any repository brings it up to date"
    return "mend it by hand: the zero-footprint profile writes nothing in the repository"


def _skill_twice(step: Step, level: str, folders: Folders) -> Tuple[str, ...]:
    """The skill this run places also at the other level."""
    if folders.project is None:
        return ()
    name = step.placement.path.parent.name
    return tuple(f"the skill {name} is in {step.placement.path} and in {other}: "
                 f"{BY_NAME[harness].skill_at_both_levels}. Keep it at one level." for harness in step.placement.harnesses
                 for other in (_other_level(BY_NAME[harness], level, folders) / name / step.placement.path.name,)
                 if os.path.lexists(other) and not same_folder(other, step.placement.path))


def _other_level(harness: Harness, level: str, folders: Folders) -> Path:
    if level == USER:
        return skills_folder(harness, folders.project)
    return home_skills_folder(harness, folders.home, folders.configured)
