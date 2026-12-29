"""The rules text and the skills the install places, as the installed package holds them (AB-D7).

Read through ``importlib.resources``, never by a path into a checkout. The starter's files are ``store/starter.py``'s
answer, not this module's. An asset the package lacks is ``AssetMissing``, naming it — a defect of the package.
"""

from __future__ import annotations

from importlib import resources

ASSETS_FOLDER = "assets"


class AssetMissing(Exception):
    """The installed package lacks an asset the install places."""


def asset_bytes(name: str) -> bytes:
    """The bytes of the asset ``name`` (a ``/``-separated path below ``assets/``), or ``AssetMissing`` naming it."""
    entry = resources.files("sessiontracking") / ASSETS_FOLDER
    for part in name.split("/"):
        entry = entry / part
    try:
        return entry.read_bytes()
    except OSError as exc:
        raise AssetMissing(f"the installed session-tracking package lacks {ASSETS_FOLDER}/{name}: {exc}") from exc
