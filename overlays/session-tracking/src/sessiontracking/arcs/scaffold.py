"""A new arc's folder, DERIVED from the register (session-arcs step 1.8; AB-D22 (2), ARC-D7).

``scaffold_arc(register, name, meta)`` returns ``{path under the tracking root: text}`` and writes
nothing — ``st-arc start`` / ``adopt`` write it and commit it:

- the arc's ``arc.yaml`` (``arc.dump_arc``), where ``schema.arc_metadata_file`` puts it;
- for every ARC-scoped role, its file: a plain ``# <name>`` title, then for each distinct
  ``ref_block`` key, in register order, a ``## <key>`` heading over an EMPTY marker pair whose prefix
  is the locator's ARC prefix (built from ``MARKER_PREFIXES`` via ``marker_prefix``, never spelled).
  A ``checklist`` role adds nothing — its file only has to exist. Several roles on one file make one
  file; two roles on one block make one pair. Shared roles are not the scaffold's.

The v11 starter templates stopped matching their own register; this cannot. **Proof by
construction:** after generating, ``locate`` is run for every arc role of ``instantiate(register,
name)`` against the generated text, and a role is refused (``ScaffoldRefusal``) when its locator
raises or finds anything but the empty block the scaffold wrote — a ``field`` or ``structural``
locator cannot be satisfied by a new file, even where a pattern happens to match a heading of the
scaffold's own. A checklist role cannot be located with no task in it; its proof is its file.

Output is byte-stable: LF only, every file ending in one newline, paths in sorted order.
"""

from __future__ import annotations

from typing import Any, Dict, List, Mapping

from sessiontracking.arc import ArcMeta, dump_arc
from sessiontracking.register import Register, instantiate, locate
from sessiontracking.register.locator import LocatorError, marker_prefix
from sessiontracking.register.schema import CHECKLIST, arc_metadata_file

#: The locator type, and the region kind, of a marker block (``locator.locate``).
REF_BLOCK = "ref_block"


class ScaffoldRefusal(Exception):
    """The register has an arc role a new arc's files cannot satisfy; fix the register."""


def scaffold_arc(register: Register, name: str, meta: ArcMeta) -> Dict[str, str]:
    """The files a new arc ``name`` starts with — see the module doc. ``register`` is AS LOADED."""
    own = instantiate(register, name)
    roles = _arc_roles(own)
    files = {arc_metadata_file(register, name): dump_arc(meta)}
    for file in _files_of(roles):
        files[file] = _file_text(name, [spec for spec in roles.values() if spec["file"] == file])
    _prove(roles, files)
    return dict(sorted(files.items()))


def _arc_roles(own: Register) -> Dict[str, Mapping[str, Any]]:
    return {role: spec for role, spec in own.items() if spec["scope"] == "arc"}


def _files_of(roles: Mapping[str, Mapping[str, Any]]) -> List[str]:
    return list(dict.fromkeys(spec["file"] for spec in roles.values()))


def _file_text(name: str, specs: List[Mapping[str, Any]]) -> str:
    prefixes = {spec["locator"]["key"]: marker_prefix(spec) for spec in specs if _is_block(spec)}
    return f"# {name}\n" + "".join(_block(key, prefix) for key, prefix in prefixes.items())


def _is_block(spec: Mapping[str, Any]) -> bool:
    locator = spec.get("locator")
    return isinstance(locator, dict) and locator.get("type") == REF_BLOCK and isinstance(locator.get("key"), str)


def _block(key: str, prefix: str) -> str:
    return f"\n## {key}\n\n<!-- {prefix}:{key} -->\n<!-- /{prefix}:{key} -->\n"


# ---- the proof ------------------------------------------------------------------------------------

def _prove(roles: Mapping[str, Mapping[str, Any]], files: Mapping[str, str]) -> None:
    for role, spec in roles.items():
        if isinstance(spec.get("locator"), dict) and spec["locator"].get("type") == CHECKLIST:
            continue  # its file is in `files`: _files_of took every arc role's
        why = _unsatisfied(spec, files[spec["file"]])
        if why:
            raise ScaffoldRefusal(
                f"role '{role}' ({spec['file']}): {why} — a new arc's file holds only what the scaffold "
                f"writes, so an arc role may use a ref_block locator (its empty marker pair is "
                f"written) or a checklist (its file exists, with no task yet). Change the role's "
                f"locator to one of those, or make the role shared.")


def _unsatisfied(spec: Mapping[str, Any], text: str) -> str:
    """Why ``locate`` does not find the empty block the scaffold wrote for ``spec`` ('' when it does)."""
    try:
        region = locate(dict(spec), text)
    except (LocatorError, ValueError, KeyError, TypeError) as exc:
        return f"its locator is not satisfied by the scaffold ({type(exc).__name__}: {exc})"
    if (region.kind, region.interior) != (REF_BLOCK, ""):
        return f"its {spec['locator'].get('type')} locator finds no block the scaffold wrote"
    return ""
