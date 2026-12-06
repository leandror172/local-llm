"""What a session-handoff register IS, per schema — and one arc's register (session-arcs step 1.2;
ARC-D6, ARC-D9).

**Two schemas.** Schema 1 (v11) spells ``.claude/`` into each role's ``file:`` and joins it to the
PROJECT root. Schema 2 resolves ``file:`` against the TRACKING root (ARC-D3, ARC-D9) and gives every
role a ``scope``:

- ``shared`` — one file every arc reads and writes (``context.md``, ``tasks.md``);
- ``arc`` — one file per arc: exactly one path segment is the literal ``{arc}``
  (``arcs/{arc}/context.md``), which ``instantiate`` replaces with the arc's folder name. A path
  that STARTS with it must be quoted in the YAML — unquoted, ``{arc}/x.md`` opens a flow mapping.

The scope also names a ``ref_block``'s markers (``locator.marker_prefix``; step 1.3, AB-D16): an
arc-scoped role's block sits between ``<!-- arc:KEY -->`` markers, a shared role's between
``<!-- ref:KEY -->`` — so ``instantiate`` must hand each role on WITH its scope.

**Parsing is not running.** The package PARSES both schemas; each caller names the schemas it can
RUN (``load_register(path, schemas=...)``, default ``(1,)``), and a register outside that set is
refused at load — before its caller joins a path. So a consumer not yet taught schema 2 fails closed
instead of reading a schema-2 path against the project root (resume would otherwise have read a
project-root ``context.md`` silently). ``st-resume --region`` learns schema 2 at build step 1.4 and
the handoff at 1.6; the installer's ``--verify`` (``overlays/lib/actions.py``) loads registers too and
is covered by the same default until Phase 4. **Not covered:** the legacy flat-module copy in
``~/.claude/tools/handoff/`` — ``run-handoff.sh``'s third fallback — has its own loader, which checks
no ``version:`` at all; it runs only when ``st-handoff`` is not on PATH.

**A ``file:`` must stay inside its root on every platform:** relative and ``/``-separated, with no
empty, ``.`` or ``..`` segment, no backslash and no drive — ``C:/x`` is relative on POSIX and absolute
on Windows, where joining it would discard the root. Braces appear only as a whole ``{arc}`` segment,
and the template is filled segment by segment, never with ``str.format``.

**Schema 1 gets no new checks** — "a v1 register loads unchanged" (build step 1.2) — except that
``version:`` must now be an integer: ``version: true`` loaded as schema 1 because ``True == 1``.
"""

from __future__ import annotations

from pathlib import PureWindowsPath
from typing import Any, List, Mapping

#: Every schema this package can PARSE. What a caller can RUN is its own ``schemas=``.
SUPPORTED_REGISTER_SCHEMAS = (1, 2)
SCOPES = ("shared", "arc")
ARC_SEGMENT = "{arc}"
#: Characters an arc's folder name may not contain: path separators, a drive colon, template braces.
_NOT_IN_ARC_NAME = frozenset("/\\:{}")


class RegistryError(Exception):
    """Raised for errors loading or parsing the registry."""

    def __init__(self, message, *, kind="internal"):
        super().__init__(message)
        self.kind = kind


class Register(dict):
    """The ``roles:`` mapping — indexed by every consumer as ``register[role]["file"]``, so a schema-1
    consumer sees exactly what it saw before — plus the schema it was written in.

    **``.version`` does not survive a plain copy:** ``dict(r)``, ``r.copy()`` and a comprehension
    return a ``dict``. Pass the ``Register`` itself; never recover the version with a ``getattr``
    default. Equality ignores it too — a ``Register`` equals a ``dict`` with the same roles.
    """

    def __init__(self, roles: Mapping[str, Any], *, version: int) -> None:
        super().__init__(roles)
        self.version = version


def validate_v2(roles: Mapping[str, Any], *, source: str) -> None:
    """Refuse a schema-2 ``roles:`` mapping that breaks the module doc's rules, naming ``source``
    and the role."""
    for name, role in roles.items():
        where = f"{source}: role {name!r}"
        if not isinstance(role, dict):
            raise RegistryError(f"{where}: must be a mapping, got {type(role).__name__} {role!r}")
        scope = role.get("scope")
        if type(scope) is not str or scope not in SCOPES:
            raise RegistryError(
                f"{where}: scope must be one of {', '.join(SCOPES)}, got {scope!r} — schema 2 "
                f"names every role's scope"
            )
        file = role.get("file")
        if type(file) is not str or not file:
            raise RegistryError(f"{where}: file must be a non-empty path, got {file!r}")
        segments = _segments(file, where)
        placeholders = segments.count(ARC_SEGMENT)
        if scope == "arc" and placeholders != 1:
            raise RegistryError(
                f"{where}: file {file!r} is arc-scoped, so exactly one path segment must be "
                f"{ARC_SEGMENT} (e.g. arcs/{ARC_SEGMENT}/context.md); found {placeholders}"
            )
        if scope == "shared" and placeholders:
            raise RegistryError(
                f"{where}: file {file!r} is shared, so it cannot contain {ARC_SEGMENT} — one file "
                f"for every arc; make the role arc-scoped instead"
            )


def instantiate(register: Register, arc: str) -> Register:
    """One arc's register: every arc-scoped role's ``{arc}`` segment replaced by ``arc``, shared roles
    as they are, the schema kept. ``arc`` is the arc's folder name and must be ONE path segment. The
    input is not modified."""
    if register.version != 2:
        raise RegistryError(
            f"arcs need register schema 2; this register is schema {register.version}"
        )
    _require_arc_name(arc)
    roles = {}
    for name, role in register.items():
        role = dict(role)
        if role["scope"] == "arc":
            # No re-check of the filled path: _require_arc_name refuses everything _segments would
            # (separators, '.', '..', empty, braces), so a re-check could never fire.
            role["file"] = "/".join(arc if s == ARC_SEGMENT else s for s in role["file"].split("/"))
        roles[name] = role
    return Register(roles, version=register.version)


def _segments(file: str, where: str) -> List[str]:
    """``file``'s ``/``-separated segments, refusing anything that could resolve outside its root."""
    if "\\" in file:
        raise RegistryError(f"{where}: file {file!r} contains a backslash — separate with /")
    windows = PureWindowsPath(file)
    if file.startswith("/") or windows.drive or windows.root:
        raise RegistryError(
            f"{where}: file {file!r} is absolute (on some platform) — it must be relative to the "
            f"tracking root"
        )
    segments = file.split("/")
    for segment in segments:
        if segment in ("", ".", ".."):
            raise RegistryError(
                f"{where}: file {file!r} has an empty, '.' or '..' segment — it must name a path "
                f"inside the tracking root"
            )
        if segment != ARC_SEGMENT and ("{" in segment or "}" in segment):
            raise RegistryError(
                f"{where}: file {file!r}: braces are allowed only as a whole {ARC_SEGMENT} segment"
            )
    return segments


def _require_arc_name(arc: object) -> None:
    if (type(arc) is not str or not arc or arc != arc.strip() or arc in (".", "..")
            or any(c in _NOT_IN_ARC_NAME or ord(c) < 32 for c in arc)):
        raise RegistryError(
            f"arc name {arc!r} must be one folder name: not empty, no surrounding spaces, not '.' "
            f"or '..', and none of / \\ : {{ }} or control characters"
        )
