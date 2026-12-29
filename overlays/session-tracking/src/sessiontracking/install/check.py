"""``st-tracking install --check``'s second half: the register's contract, under schema 2 (step 4.1; contract 3.8).

The register checked is the tracking root's — in a clone a setting points at a store (``profile.names_an_external_root``,
N5), the store's; a store that cannot be
used is said in the store check's own sentence (``store.usable.store_finding``) and nothing else is asked. Then:

- every SHARED role's locator resolves in its file (a ``checklist`` role: its file exists — it cannot be located
  while it holds no task);
- every ARC role's, for each arc the tracking folder holds — a folder of ``layout.arcs`` holding its ``arc.yaml``,
  a closed arc too;
- an arc kept only on another branch is not checked: ``ON_OTHER_BRANCHES`` says so in every answer.

A ``RoleCheck`` RECORDS a role's answer; ``Contract.holds`` is whether every role resolves.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping, Optional, Tuple

from sessiontracking import fileio
from sessiontracking.install.profile import names_an_external_root
from sessiontracking.register import RegistryError, instantiate, load_register, locate
from sessiontracking.register.locator import LocatorError
from sessiontracking.register.schema import ARC_FILE, CHECKLIST, Register
from sessiontracking.roots import Roots
from sessiontracking.store.usable import store_finding

ON_OTHER_BRANCHES = ("an arc kept only on another branch is not checked: only the arcs whose folders the tracking "
                     "folder holds are")


@dataclass(frozen=True)
class RoleCheck:
    role: str
    arc: Optional[str]
    file: str
    resolves: bool
    why: str = ""


@dataclass(frozen=True)
class Contract:
    register: str
    holds: bool
    roles: Tuple[RoleCheck, ...] = ()
    sentences: Tuple[str, ...] = ()


def register_contract(roots: Roots) -> Contract:
    """The register's contract at ``roots`` — see the module doc."""
    finding = store_finding(roots) if names_an_external_root(roots) else None
    if finding is not None:
        return Contract(str(roots.registry), False, sentences=(finding.reason,))
    try:
        register = load_register(roots.registry, schemas=(2,), whole_roles=True)
    except RegistryError as exc:
        return Contract(str(roots.registry), False, sentences=(str(exc),))
    try:
        checks = _shared_checks(register, roots.tracking) + _arc_checks(register, roots.tracking)
    except RegistryError as exc:  # a folder no arc can be named as, made by hand (T-284)
        return Contract(str(roots.registry), False, sentences=(f"{roots.tracking / register.layout.arcs}: {exc}",))
    return Contract(str(roots.registry), all(check.resolves for check in checks), checks, (ON_OTHER_BRANCHES,))


def _shared_checks(register: Register, tracking: Path) -> Tuple[RoleCheck, ...]:
    return tuple(_role_check(name, None, spec, tracking) for name, spec in register.items() if spec["scope"] == "shared")


def _arc_checks(register: Register, tracking: Path) -> Tuple[RoleCheck, ...]:
    return tuple(_role_check(name, arc, spec, tracking)
                 for arc in arcs_held(register, tracking)
                 for name, spec in instantiate(register, arc).items() if spec["scope"] == "arc")


def arcs_held(register: Register, tracking: Path) -> Tuple[str, ...]:
    """The arcs the tracking folder holds: each folder of ``layout.arcs`` that holds its ``arc.yaml``."""
    folder = tracking / register.layout.arcs
    if not folder.is_dir():
        return ()
    return tuple(entry.name for entry in sorted(folder.iterdir()) if (entry / ARC_FILE).is_file())


def _role_check(name: str, arc: Optional[str], spec: Mapping[str, Any], tracking: Path) -> RoleCheck:
    path = tracking.joinpath(*spec["file"].split("/"))
    why = _why_it_does_not_resolve(spec, path)
    return RoleCheck(name, arc, spec["file"], not why, why)


def _why_it_does_not_resolve(spec: Mapping[str, Any], path: Path) -> str:
    """'' when the role resolves in ``path``, else why not."""
    if spec["locator"]["type"] == CHECKLIST:
        return "" if path.is_file() else f"{path} does not exist"
    try:
        locate(dict(spec), fileio.read_text(path))
    except OSError as exc:
        return f"{path} cannot be read: {exc.strerror or exc}"
    except (LocatorError, ValueError, KeyError) as exc:
        return str(exc)
    return ""
