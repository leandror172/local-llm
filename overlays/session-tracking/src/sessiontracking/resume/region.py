"""Fetch one region with its base hash — `st-resume --region <role> [--arc NAME]` (session-arcs
step 1.4; ARC-D12, ARC-D17).

What a session reads before it authors a replacement. The base travels in the handoff payload, and
the handoff refuses when the region no longer hashes to it (step 1.5) — so this module resolves a
role exactly as the handoff does: the register's own `locate()`, and the root the register's schema
names (`roots.register_root`). It replaces `ref-lookup.sh` in the skill, which is bash and returns
no hash.

This was the first consumer that RAN register schema 2. The render path (`st-resume` with no
`--region`) runs it too since step 2.1 (`cli.SUMMARY_SCHEMAS`).

Only a role with content to replace can be fetched: `ref_block` and `field`. A `structural` role is
an insertion point and a `checklist` role needs a task id — neither has a region a second session
could overwrite.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from sessiontracking import fileio
from sessiontracking.arcs.keys import arc_name_as_its_folder_spells
from sessiontracking.conflicts import CopiesUnknown, copies_beside, refusal_sentence
from sessiontracking.register import (
    LocatorError, Register, instantiate, load_register, locate, region_base,
)
from sessiontracking.roots import Roots, check_v1_register_fits, register_root

#: The register schemas the fetch runs.
FETCH_SCHEMAS = (1, 2)
#: Locator types whose region holds content a handoff replaces.
FETCHABLE = ("ref_block", "field")


class RegionFetchError(Exception):
    """The region cannot be fetched; the message says what to change."""


@dataclass(frozen=True)
class Fetched:
    base: str
    interior: str

    def render(self) -> str:
        """The wire format: line 1 is the base; everything after it is the interior, as it is in the
        file (LF line ends — a native-Windows text-mode stdout respells them CRLF, which the base,
        computed from the file, never sees)."""
        return f"base: {self.base}\n{self.interior}"


def fetch_region(roots: Roots, registry_path: Path, role_name: str, arc: Optional[str] = None) -> Fetched:
    """The region ``role_name`` names, for arc ``arc`` (its folder name) when one is given.

    The arc is named as its folder spells it (``keys.arc_name_as_its_folder_spells``; T-194, AB-D31 (4)) once the
    register is loaded, before its role is instantiated: a refusal that quotes the arc or its path says the folder's
    name, in whatever letter case it was typed; a name no folder answers to is quoted as typed.

    Raises ``RegistryError`` / ``RootError`` from the register and the root, and
    ``RegionFetchError`` for everything about the role and its file.
    """
    register = load_register(registry_path, schemas=FETCH_SCHEMAS, whole_roles=True)
    check_v1_register_fits(roots, register)
    arc = None if arc is None else arc_name_as_its_folder_spells(roots, register, arc)
    role = _role(register, role_name, arc)
    target = register_root(roots, register) / role["file"]
    _refuse_a_conflicted_copy(roots, register, target)
    if not target.exists():
        raise RegionFetchError(f"role {role_name!r} points at a file that does not exist: {target}")
    try:
        region = locate(role, fileio.read_text(target))
    except LocatorError as exc:
        raise RegionFetchError(str(exc)) from exc
    return Fetched(region_base(region), region.interior)


def _refuse_a_conflicted_copy(roots: Roots, loaded: Register, target: Path) -> None:
    """Refuse when a sync tool's conflicted copy lies beside the file ``target`` (session-arcs step 3.3; AB-D28
    (4)): what is fetched is the text the next handoff replaces, and the copy may hold the right one. It is
    refused too when git cannot say whether what lies there is tracked. Copies of other files are not this
    fetch's to report; under schema 1 there is none (``conflicts``)."""
    try:
        copies = copies_beside(roots.tracking, loaded, target)
    except CopiesUnknown as exc:
        raise RegionFetchError(str(exc)) from exc
    if copies:
        raise RegionFetchError(refusal_sentence(copies))


def _role(register: Register, name: str, arc: Optional[str]) -> dict:
    if name not in register:
        raise RegionFetchError(
            f"the register has no role {name!r}. Its roles: {', '.join(sorted(register))}")
    if arc is not None:
        # Always, even for a shared role: `instantiate` owns the arc-name rules and the refusal of
        # arcs under schema 1, and an arc session passes --arc on every fetch.
        register = instantiate(register, arc)
    role = register[name]
    if arc is None and role.get("scope") == "arc":
        # Before the path is joined: an unfilled {arc} would surface as a missing file.
        raise RegionFetchError(
            f"role {name!r} is arc-scoped — one file per tracking arc. Say which arc: pass --arc <name>")
    kind = role.get("locator", {}).get("type")
    if kind not in FETCHABLE:
        raise RegionFetchError(
            f"role {name!r} has a {kind} locator: it marks where a handoff inserts or checks off, not "
            f"a region it replaces, so there is nothing to fetch. Fetchable: {', '.join(FETCHABLE)}")
    return role
