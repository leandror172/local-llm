"""The starter's files — what a new tracking store starts with (row 4.7; AB-D7, AB-D33 (4)).

``starter_files()`` is THE answer to "which files are the starter's, and their bytes": a path under
the tracking root mapped to the bytes the installed package holds under ``assets/starter/``, read
through ``importlib.resources``. The names come from ``STARTER_FILES``, an explicit list — a stray
file in that folder is never the starter's — and a name the package lacks is ``StarterMissing``,
which names it.

``st-tracking init --external`` seeds these into a store it creates (``store/init.py``);
``st-tracking install`` places them in the new ``.tracking/`` of an in-repo repository that holds no
register (step 4.1, ``install/placements.py``). Nothing here knows about stores.
"""

from __future__ import annotations

from importlib import resources
from typing import Dict

#: The starter's files, as paths under the tracking root — in the order init names them.
STARTER_FILES = ("handoff/registry.yaml", "resume.yaml", "context.md", "tasks.md")
#: Where the package holds them, below the ``sessiontracking`` package.
STARTER_FOLDER = ("assets", "starter")


class StarterMissing(Exception):
    """The installed package lacks a starter file: a defect of the package, not of the store."""


def starter_files() -> Dict[str, bytes]:
    """Every starter file: its path under the tracking root → the bytes the package holds."""
    return {name: _shipped_bytes(name) for name in STARTER_FILES}


def _shipped_bytes(name: str) -> bytes:
    """The bytes of the starter file ``name``, or ``StarterMissing`` naming it."""
    entry = resources.files("sessiontracking")
    for part in (*STARTER_FOLDER, *name.split("/")):
        entry = entry / part
    try:
        return entry.read_bytes()
    except OSError as exc:
        raise StarterMissing(
            f"the installed session-tracking package lacks its starter file {name} "
            f"({'/'.join(STARTER_FOLDER)}/{name}): {exc}") from exc
