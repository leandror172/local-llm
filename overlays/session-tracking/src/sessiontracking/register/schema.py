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

**Tasks (step 1.7; AB-D21 (2), (3)).** A schema-2 register states the key of every task id filed
outside an arc — a top-level ``task_key:``, ``T`` when absent (``parse_task_key``). A task file is
the file of a role whose ``write_mode`` is ``checkoff`` — found by that property, never by a role
name: at most one such role per scope (one shared file, one per arc), its locator a ``checklist``.
``task_files`` gives a register's own, ``every_task_file`` the shared one and each named arc's (the
caller lists the arcs; nothing here reads the disk), ``is_task_append`` whether a role files tasks.
A schema-2 register carries ``REGISTER_KEYS_V2`` at its top level and nothing else
(``refuse_unknown_keys_v2``, slice B): ``task-key: L`` loaded silently and minted under ``T``.

**Schema 1 gets no new checks** — "a v1 register loads unchanged" (build step 1.2) — except that
``version:`` must now be an integer: ``version: true`` loaded as schema 1 because ``True == 1``.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path, PureWindowsPath
from typing import Any, Dict, Iterable, List, Mapping, Optional, Tuple

#: Every schema this package can PARSE. What a caller can RUN is its own ``schemas=``.
SUPPORTED_REGISTER_SCHEMAS = (1, 2)
SCOPES = ("shared", "arc")
ARC_SEGMENT = "{arc}"
#: Characters one folder name may not contain: path separators, a drive colon, template braces — and the
#: three git reads as a PATTERN in a path it is handed (``*``, ``?``, ``[``): an arc named ``w?rk`` reached
#: the files of ``w0rk`` beside it (cloud review U3). ``*`` and ``?`` are no file name on a Windows disk either.
_NOT_IN_ARC_NAME = frozenset("/\\:{}*?[")
#: An arc's metadata file, directly inside its folder.
ARC_FILE = "arc.yaml"
#: Schema-1 roles schema 2 has no use for: each session is an entry file, and there is no log header.
RETIRED_ROLES = ("log-entry", "header-current-session", "header-current-layer")
#: The key of the task ids filed outside any arc when the register states none (AB-D21 (2)).
DEFAULT_TASK_KEY = "T"
#: ARC-D13's key format (``arc.KEY_PATTERN``) but one letter is enough: ``T`` and ``L`` are what the
#: repositories file under today. ASCII by construction; always match with ``fullmatch``.
TASK_KEY_PATTERN = re.compile(r"[A-Z][A-Z0-9]{0,5}")
#: The write mode that makes a role's file a task file (AB-D21 (3)), and the locator it needs.
CHECKOFF, CHECKLIST, APPEND = "checkoff", "checklist", "append"
#: Every top-level key a schema-2 register may carry — what ``load_register``, the one parser of
#: ``registry.yaml``, reads (step 1.7). Anything else is refused (``refuse_unknown_keys_v2``).
REGISTER_KEYS_V2 = ("version", "roles", "layout", "task_key")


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
    default. ``.loaded_from`` (T-171), the file it was loaded from, is shed the same way. Equality
    ignores both — a ``Register`` equals a ``dict`` with the same roles.
    """

    def __init__(self, roles: Mapping[str, Any], *, version: int, layout: Optional[Layout] = None,
                 task_key: Optional[str] = None, loaded_from: Optional[Path] = None) -> None:
        super().__init__(roles)
        self.version = version
        #: The file ``load_register`` read — by name, or the tracking root's own (AB-D33 (6)); ``None`` for a
        #: ``Register`` built by hand.
        self.loaded_from = loaded_from
        #: Schema 2's folder names (the defaults unless given); ``None`` under schema 1, which has
        #: neither arcs nor entry folders. Shed by a plain copy, exactly as ``.version`` is.
        self.layout = (layout or Layout()) if version == 2 else None
        #: Schema 2's key of task ids filed outside any arc (``DEFAULT_TASK_KEY`` unless given);
        #: ``None`` under schema 1, which reads no such key. Shed by a plain copy too.
        self.task_key = (DEFAULT_TASK_KEY if task_key is None else task_key) if version == 2 else None


@dataclass(frozen=True)
class TaskFile:
    """One task file: the checkoff role that owns it and that role's mapping with its file filled
    for one arc — what ``locate(spec, text, task_id=...)`` takes. ``spec`` is a copy."""

    role: str
    spec: Dict[str, Any]

    @property
    def file(self) -> str:
        """The task file, relative to the tracking root."""
        return self.spec["file"]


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
                f"not '.' or '..', and none of / \\ : {{ }} * ? [), got {type(value).__name__} {value!r} — "
                f"quote it if YAML read it as something else")
    layout = Layout(**raw)
    if layout.arcs.casefold() == layout.sessions.casefold():
        raise RegistryError(
            f"{where}: arcs and sessions must differ (both are {layout.arcs!r} and "
            f"{layout.sessions!r}; case does not tell folders apart on Windows or macOS) — one "
            f"folder cannot hold both the no-arc entries and every arc")
    return layout


def parse_task_key(raw: object, *, source: str) -> str:
    """The ``task_key:`` of a schema-2 register, as loaded from YAML. The loader passes
    ``DEFAULT_TASK_KEY`` when the key is absent, so one stated with no value is refused, not
    defaulted — ids minted under a key nobody chose would be wrong without a word."""
    if type(raw) is str and TASK_KEY_PATTERN.fullmatch(raw):
        return raw
    raise RegistryError(
        f"{source}: task_key must be an uppercase letter followed by at most five uppercase letters "
        f"or digits (T, L, OPS2), got {type(raw).__name__} {raw!r} — it is the KEY of every KEY-N "
        f"task id filed outside an arc; quote it if YAML read it as something else")


def refuse_unknown_keys_v2(data: Mapping[Any, Any], *, source: str) -> None:
    """Refuse a schema-2 register with a top-level key nothing reads (step 1.7). ``task-key: L`` loaded
    silently, and every id outside an arc would have been checked against ``T``. Schema 1 is not asked."""
    # str(): an unquoted `on:` KEY loads as True, and sorted() cannot order a bool against a str.
    unknown = sorted(str(key) for key in data if key not in REGISTER_KEYS_V2)
    if unknown:
        hints = [f"{key} is spelled {key.replace('-', '_')}" for key in unknown
                 if key.replace("-", "_") in REGISTER_KEYS_V2]
        raise RegistryError(
            f"{source}: unknown top-level key(s) {', '.join(unknown)} — a schema-2 register takes "
            f"{', '.join(REGISTER_KEYS_V2)}{' (' + '; '.join(hints) + ')' if hints else ''}. A key "
            f"nothing reads would be silently ignored")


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
        _require_checklist_locator(role, where)
    _require_one_task_file_per_scope(roles, source)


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
            role["file"] = _filled(role["file"], arc)
        roles[name] = role
    return Register(roles, version=register.version, layout=register.layout, task_key=register.task_key,
                    loaded_from=register.loaded_from)


# ---- task files (AB-D21 (3)): found by write_mode checkoff, never by a role name -----------------

def task_files(register: Register) -> Tuple[TaskFile, ...]:
    """The task files THIS register writes to: the shared one, then — for one arc's register
    (``instantiate``) — that arc's. A register as loaded names no one arc, so its arc task file is
    not among them: a session outside any arc files to the shared task file."""
    return tuple(TaskFile(name, dict(role)) for name, role in _task_roles(register) if not _names_every_arc(role))


def every_task_file(register: Register, arcs: Iterable[str]) -> Tuple[TaskFile, ...]:
    """Every task file a checkoff may reach (AB-D21 (4)): the shared one, then each arc's in the order
    ``arcs`` gives — folder names the CALLER found; nothing here reads the disk. Takes the register
    AS LOADED: one arc's register has its arc task file filled, and would name it for every arc."""
    arcs = tuple(arcs)
    for arc in arcs:
        _require_arc_name(arc)
    tasks: List[TaskFile] = []
    for name, role in _task_roles(register):
        if role["scope"] == "shared":
            tasks.append(TaskFile(name, dict(role)))
            continue
        _require_every_arc(name, role)
        tasks.extend(TaskFile(name, {**role, "file": _filled(role["file"], arc)}) for arc in arcs)
    return tuple(tasks)


def is_task_append(register: Register, role: str) -> bool:
    """Whether ``role`` files new tasks (AB-D21 (1)): it appends, and its file is a task file. A
    register as loaded and one arc's agree — an append role and its scope's checkoff role are filled
    alike. ``KeyError`` for a role the register does not have."""
    checkoff_files = {task["file"] for _, task in _task_roles(register)}
    spec = register[role]
    return spec.get("write_mode") == APPEND and spec["file"] in checkoff_files


def _task_roles(register: Register) -> List[Tuple[str, Mapping[str, Any]]]:
    """The register's checkoff roles, the shared one first."""
    if register.version != 2:
        raise RegistryError(
            f"task files by write_mode need register schema 2; this register is schema "
            f"{register.version}, whose checkoff role is found by its name")
    roles = [(name, role) for name, role in register.items() if role.get("write_mode") == CHECKOFF]
    return sorted(roles, key=lambda item: SCOPES.index(item[1]["scope"]))


def _names_every_arc(role: Mapping[str, Any]) -> bool:
    """An arc role as loaded — its file still holds the ``{arc}`` segment ``instantiate`` fills (an
    arc name cannot be ``{arc}``, so a filled file never does)."""
    return role["scope"] == "arc" and ARC_SEGMENT in role["file"].split("/")


def _require_every_arc(name: str, role: Mapping[str, Any]) -> None:
    if not _names_every_arc(role):
        raise RegistryError(
            f"role {name!r}: its file {role['file']!r} is one arc's already — every_task_file takes "
            f"the register as loaded, whose arc task file names every arc by {ARC_SEGMENT}")


#: The keys a role may state. A misspelled one was silently dropped, and `locator:` misspelled a ``KeyError`` later.
ROLE_KEYS = ("description", "scope", "file", "locator", "write_mode", "used_by")
WRITE_MODES = ("replace", "prepend", APPEND, CHECKOFF, "nomodel")
#: The locator types, each with the keys it cannot be read without.
LOCATOR_KEYS = {"ref_block": ("key",), "field": ("label",), "structural": ("pattern", "occurrence", "position"), CHECKLIST: ()}


def refuse_misspelled_roles(roles: Mapping[str, Any], *, source: str, whole_roles: bool = False) -> None:
    """Refuse a role that states a key no role has, or a value no command could follow — either schema, naming the
    file, the role and the key (T-284; ruled 2026-12-29). A role that LACKS its file, locator or write mode is refused
    where ``whole_roles`` alone: a command that reads no region, ``st-harvest``, needs none."""
    for name, role in roles.items():
        where = f"{source}: role {name!r}"
        if not isinstance(role, dict):
            raise RegistryError(f"{where}: must be a mapping, got {type(role).__name__} {role!r}")
        unknown = sorted(str(key) for key in role if key not in ROLE_KEYS)
        if unknown:
            raise RegistryError(f"{where}: unknown key(s) {', '.join(unknown)} — a role takes {', '.join(ROLE_KEYS)}; "
                                f"check the spelling")
        if whole_roles and not (type(role.get("file")) is str and role["file"]):
            raise RegistryError(f"{where}: `file:` must be a path, got {role.get('file')!r}")
        if whole_roles or "write_mode" in role:
            _refuse_a_write_mode_nobody_knows(role.get("write_mode"), where)
        if whole_roles or "locator" in role:
            _refuse_a_locator_nobody_can_follow(role.get("locator"), where)


def _refuse_a_write_mode_nobody_knows(mode: Any, where: str) -> None:
    if type(mode) is not str or mode not in WRITE_MODES:
        raise RegistryError(f"{where}: `write_mode:` must be one of {', '.join(WRITE_MODES)}, got {mode!r}")


def _refuse_a_locator_nobody_can_follow(locator: Any, where: str) -> None:
    kind = locator.get("type") if isinstance(locator, dict) else None
    if type(kind) is not str or kind not in LOCATOR_KEYS:
        raise RegistryError(f"{where}: `locator:` must be a mapping whose `type:` is one of {', '.join(LOCATOR_KEYS)}, "
                            f"got {locator!r}")
    missing = [f"`{key}:`" for key in LOCATOR_KEYS[kind] if locator.get(key) in (None, "")]
    if missing:
        raise RegistryError(f"{where}: a {kind} locator needs {', '.join(missing)}, got {locator!r}")
    if kind != "ref_block" and not all(type(locator[key]) is str for key in ("label", "pattern") if key in locator):
        raise RegistryError(f"{where}: a {kind} locator's `label:` or `pattern:` is text — quote it, got {locator!r}")
    if kind == "structural":
        _refuse_a_pattern_that_is_no_expression(locator["pattern"], where)
    if kind == "structural" and not (type(locator["occurrence"]) is int and locator["occurrence"] >= 1
                                     and locator["position"] in ("before", "after")):
        raise RegistryError(f"{where}: a structural locator's `occurrence:` is a whole number, 1 or more, and its "
                            f"`position:` is before or after, got {locator!r}")


def _refuse_a_pattern_that_is_no_expression(pattern: str, where: str) -> None:
    try:
        re.compile(pattern)
    except (re.error, OverflowError) as exc:
        raise RegistryError(f"{where}: `pattern:` {pattern!r} is no regular expression: {exc}") from exc


def _require_checklist_locator(role: Mapping[str, Any], where: str) -> None:
    """A checkoff flips the one ``- [ ]`` line its id names — what a ``checklist`` locator finds."""
    locator = role.get("locator")
    if role.get("write_mode") == CHECKOFF and not (isinstance(locator, dict) and locator.get("type") == CHECKLIST):
        raise RegistryError(
            f"{where}: write_mode checkoff flips the one task line its id names, so its locator must "
            f"be {{type: {CHECKLIST}}}, got {locator!r}")


def _require_one_task_file_per_scope(roles: Mapping[str, Any], source: str) -> None:
    """One shared task file and one per arc: code asks for THE task file by write mode, so a second
    checkoff role in a scope — even on the same file — would make it two."""
    for scope in SCOPES:
        names = [name for name, role in roles.items()
                 if role.get("write_mode") == CHECKOFF and role["scope"] == scope]
        if len(names) > 1:
            raise RegistryError(
                f"{source}: roles {', '.join(map(repr, names))} are all {scope} roles with write_mode "
                f"{CHECKOFF} — a register has at most one task file per scope (one shared, one per "
                f"arc), and the handoff finds it by that write mode")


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


def _filled(file: str, arc: str) -> str:
    """``file`` with its ``{arc}`` segment replaced by ``arc`` — segment by segment, never with
    ``str.format``. The caller has checked ``arc`` is one folder name."""
    return "/".join(arc if segment == ARC_SEGMENT else segment for segment in file.split("/"))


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
            f"or '..', and none of / \\ : {{ }} * ? [ or control characters"
        )
