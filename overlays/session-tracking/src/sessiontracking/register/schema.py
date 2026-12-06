"""What a session-handoff register IS, per schema — and one arc's register (session-arcs step 1.2;
ARC-D6, ARC-D9).

**Two schemas.** Schema 1 (v11) spells ``.claude/`` into each role's ``file:`` and joins it to the
PROJECT root. Schema 2 resolves ``file:`` against the TRACKING root (ARC-D3, ARC-D9) and gives every
role a ``scope``:

- ``shared`` — one file every arc reads and writes (``context.md``, ``tasks.md``);
- ``arc`` — one file per arc: exactly one path segment is the literal ``{arc}``
  (``arcs/{arc}/context.md``), which ``instantiate`` replaces with the arc's folder name.

**The layout (step 1.6; ARC-D3, AB-D20 (5)).** A schema-2 register may carry a ``layout:`` block —
``arcs:`` and ``sessions:``, one folder name each, defaulting to ARC-D3's. It gives the arc folder
ONE spelling: an arc role's ``file:`` must start with ``<arcs>/{arc}/``, and the code derives the
arc's ``arc.yaml`` and the entry folders from the same two names (``arc_metadata_file``,
``arc_sessions_folder``, ``shared_sessions_folder``). It also fences what the handoff writes WHOLE
— entry files, ``LATEST``, ``arc.yaml`` — from the roles, which edit regions; a shared role may not
sit under ``<arcs>/`` at all (an arc file found by ``ref:`` markers, ARC-D7). And the three roles
schema 2 no longer consumes (``RETIRED_ROLES``) are refused, never ignored: a role nothing reads
loads fine and silently does nothing.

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

from dataclasses import dataclass
from pathlib import PureWindowsPath
from typing import Any, List, Mapping, Optional

#: Every schema this package can PARSE. What a caller can RUN is its own ``schemas=``.
SUPPORTED_REGISTER_SCHEMAS = (1, 2)
SCOPES = ("shared", "arc")
ARC_SEGMENT = "{arc}"
#: Characters one folder name may not contain: path separators, a drive colon, template braces.
_NOT_IN_ARC_NAME = frozenset("/\\:{}")
#: An arc's metadata file, directly inside its folder.
ARC_FILE = "arc.yaml"
#: Schema-1 roles schema 2 has no use for: each session is an entry file, and there is no log header.
RETIRED_ROLES = ("log-entry", "header-current-session", "header-current-layer")


@dataclass(frozen=True)
class Layout:
    """The two folder names a schema-2 register fixes below the tracking root (ARC-D3)."""

    arcs: str = "arcs"
    sessions: str = "sessions"


LAYOUT_KEYS = ("arcs", "sessions")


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

    def __init__(self, roles: Mapping[str, Any], *, version: int, layout: Optional[Layout] = None) -> None:
        super().__init__(roles)
        self.version = version
        #: Schema 2's folder names (the defaults unless given); ``None`` under schema 1, which has
        #: neither arcs nor entry folders. Shed by a plain copy, exactly as ``.version`` is.
        self.layout = (layout or Layout()) if version == 2 else None


def parse_layout(raw: object, *, source: str) -> Layout:
    """The ``layout:`` block of a schema-2 register, as loaded from YAML. Absent (``None``) gives the
    defaults; so does a key left out. Each value must be ONE folder name, and the two must differ —
    also where case does not count, as on Windows and macOS."""
    if raw is None:
        return Layout()
    where = f"{source}: layout"
    if not isinstance(raw, dict):
        raise RegistryError(f"{where}: must be a mapping of {', '.join(LAYOUT_KEYS)}, got "
                            f"{type(raw).__name__} {raw!r}")
    # str(): an unquoted `on:` KEY loads as True, and sorted() cannot order a bool against a str.
    unknown = sorted(str(key) for key in raw if key not in LAYOUT_KEYS)
    if unknown:
        raise RegistryError(f"{where}: unknown key(s) {', '.join(unknown)} — it takes "
                            f"{', '.join(LAYOUT_KEYS)}")
    for key, value in raw.items():
        if not _is_one_folder_name(value):
            raise RegistryError(
                f"{where}: {key} must be one folder name (text; not empty, no surrounding spaces, "
                f"not '.' or '..', and none of / \\ : {{ }}), got {type(value).__name__} {value!r} — "
                f"quote it if YAML read it as something else")
    layout = Layout(**raw)
    if layout.arcs.casefold() == layout.sessions.casefold():
        raise RegistryError(
            f"{where}: arcs and sessions must differ (both are {layout.arcs!r} and "
            f"{layout.sessions!r}; case does not tell folders apart on Windows or macOS) — one "
            f"folder cannot hold both the no-arc entries and every arc")
    return layout


def validate_v2(roles: Mapping[str, Any], *, source: str, layout: Optional[Layout] = None) -> None:
    """Refuse a schema-2 ``roles:`` mapping that breaks the module doc's rules, naming ``source``
    and the role. ``layout`` defaults to ARC-D3's names."""
    layout = layout or Layout()
    for name, role in roles.items():
        where = f"{source}: role {name!r}"
        if name in RETIRED_ROLES:
            raise RegistryError(
                f"{where}: register schema 2 has no such role — every session is written as an "
                f"entry file under layout.sessions, and there is no session-log header. Remove it; "
                f"declared, it would be silently ignored")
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
        _require_in_layout(scope, segments, file, layout, where)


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
    return Register(roles, version=register.version, layout=register.layout)


# ---- the paths the code derives from the layout (relative to the tracking root) ----------------

def arc_folder(register: Register, arc: str) -> str:
    """Arc ``arc``'s folder: ``<arcs>/<arc>``."""
    layout = _layout_of(register)
    _require_arc_name(arc)
    return f"{layout.arcs}/{arc}"


def arc_metadata_file(register: Register, arc: str) -> str:
    """Arc ``arc``'s ``arc.yaml``."""
    return f"{arc_folder(register, arc)}/{ARC_FILE}"


def arc_sessions_folder(register: Register, arc: str) -> str:
    """Where arc ``arc``'s session entries are written."""
    return f"{arc_folder(register, arc)}/{_layout_of(register).sessions}"


def shared_sessions_folder(register: Register) -> str:
    """Where the entries of sessions outside any arc are written, with their ``LATEST``."""
    return _layout_of(register).sessions


def _layout_of(register: Register) -> Layout:
    if register.version != 2:
        raise RegistryError(
            f"arcs and session entries need register schema 2; this register is schema {register.version}"
        )
    return register.layout


def _require_in_layout(scope: str, segments: List[str], file: str, layout: Layout, where: str) -> None:
    """One spelling for the arc folder, and the fence around what the handoff writes whole. Folder
    names are compared without regard to case where the question is "is this INSIDE it": on Windows
    and macOS it would be."""
    arcs, sessions = layout.arcs.casefold(), layout.sessions.casefold()
    if scope == "shared":
        if segments[0].casefold() in (arcs, sessions):
            raise RegistryError(
                f"{where}: file {file!r} is inside layout.{'arcs' if segments[0].casefold() == arcs else 'sessions'} "
                f"({segments[0]}/) — the arcs folder holds arc-scoped files only, and the sessions "
                f"folder holds the entries the handoff writes whole")
        return
    prefix = f"{layout.arcs}/{ARC_SEGMENT}/"
    if segments[:2] != [layout.arcs, ARC_SEGMENT] or len(segments) < 3:
        raise RegistryError(
            f"{where}: file {file!r} is arc-scoped, so it must start with {prefix} — layout.arcs is "
            f"where every arc's folder is, and the handoff looks for the arc's {ARC_FILE} there")
    inside = [segment.casefold() for segment in segments[2:]]
    if inside[0] == sessions or inside == [ARC_FILE]:
        raise RegistryError(
            f"{where}: file {file!r} points at what the handoff writes whole — the arc's "
            f"{ARC_FILE}, and its entries under layout.sessions ({layout.sessions}/); a role "
            f"edits a region of a file it shares with nothing else")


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


def _is_one_folder_name(name: object) -> bool:
    return (type(name) is str and bool(name) and name == name.strip() and name not in (".", "..")
            and not any(c in _NOT_IN_ARC_NAME or ord(c) < 32 for c in name))


def _require_arc_name(arc: object) -> None:
    if not _is_one_folder_name(arc):
        raise RegistryError(
            f"arc name {arc!r} must be one folder name: not empty, no surrounding spaces, not '.' "
            f"or '..', and none of / \\ : {{ }} or control characters"
        )
