"""The checks a new arc's key and folder name must pass (session-arcs step 1.8; ARC-D13, AB-D22).

``st-arc start`` and ``adopt`` call ``check_new_arc``, which raises the FIRST refusal, in this order:

1. **Format** — ``arc.validate_key``: uppercase ASCII letters and digits, 2-6 characters, starting
   with a letter. The folder name must be one folder (``schema.arc_folder``). Nothing is read yet.
2. **Reserved** — the register's ``task_key`` (the key of every task id filed outside an arc), and
   ``s``, the handle letter of sessions outside any arc, in either case. A one-letter key never gets
   here (format refuses it), so in practice only a longer ``task_key`` (``OPS``) is refused by this.
3. **Another arc's key, or its folder name** — every ``arc.yaml`` directly under the layout's arcs
   folder on every LOCAL BRANCH and every REMOTE-TRACKING REF, as they are, plus the working tree's
   own arcs folder. **Nothing is fetched**: a branch pushed since the last fetch is not seen, and
   every refusal that rests on refs says so. A closed arc still holds its key — retirement is the
   folder staying (ARC-D13). A folder name is compared without regard to case, as Windows and macOS
   would. An ``arc.yaml`` that cannot be read refuses too, naming its ref and file: it cannot be
   shown not to hold the key (the 1.6 precedent, ``schema2._refuse_a_forgotten_arc``). A folder with
   no ``arc.yaml`` holds no key, but its name is in use.
4. **A ``KEY-<digit>`` prefix in tracked text** — ONE ``git grep`` over the checkout's tracked text
   files, its lines then filtered by ``locator.key_prefix_pattern`` — the boundary rule of the
   task-id helpers, so this scan and a checkoff never disagree on where an id starts. ``GPT`` is
   refused in a repository that says "GPT-5" (ARC-D13's measured case).

``scan_arcs`` is also what ``st-arc list`` prints from: one ``ArcRecord`` per arc folder and
``arc.yaml`` CONTENT, naming every ref — and the working tree — that carries it; the unreadable ones
are reported, never raised, so one broken file does not hide every other arc.

Git is read through an injected adapter (``handoff.gitio.SubprocessGit``): ``branch_refs``,
``subfolders``, ``read_objects``, ``grep_tracked``. Paths are handed to it ABSOLUTE (the store seam).
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

from sessiontracking import fileio
from sessiontracking.arc import ArcError, ArcMeta, parse_arc, validate_key
from sessiontracking.register.locator import key_prefix_pattern
from sessiontracking.register.schema import ARC_FILE, Register, RegistryError, arc_folder

#: Where an arc seen on disk, not on a ref, is said to be.
WORKING_TREE = "working tree"
#: The handle letter of sessions outside any arc (``s141``) — reserved in either case.
HANDLE_LETTER = "s"
#: How many tracked lines a KEY-N refusal names before it only counts.
SHOWN_LINES = 5
NOT_FETCHED = "refs are read as they are; nothing was fetched"


@dataclass(frozen=True)
class ArcRecord:
    """One arc as some refs (and perhaps the working tree) hold it: its folder name, its metadata,
    and every place that holds exactly that — the working tree first, then refs by full name."""

    name: str
    meta: ArcMeta
    where: Tuple[str, ...]


@dataclass(frozen=True)
class ArcFolder:
    """A folder directly under the arcs folder, and every place it exists — with or without an
    ``arc.yaml``."""

    name: str
    where: Tuple[str, ...]


@dataclass(frozen=True)
class UnreadableArc:
    """An ``arc.yaml`` that is not a readable arc: ``file`` as git names it (or its absolute path in
    the working tree), and why."""

    name: str
    file: str
    where: Tuple[str, ...]
    reason: str


@dataclass(frozen=True)
class ArcScan:
    arcs: Tuple[ArcRecord, ...]
    folders: Tuple[ArcFolder, ...]
    unreadable: Tuple[UnreadableArc, ...]


@dataclass(frozen=True)
class KeyPrefixHit:
    """A tracked line that holds a ``KEY-<digit>`` prefix: its path from the top of the repository,
    and its 1-based number."""

    path: str
    line: int


class NewArcRefusal(Exception):
    """A new arc's key or name is refused; the message says what to choose instead."""


class MalformedKeyRefusal(NewArcRefusal):
    """The key breaks ARC-D13's format."""


class MalformedArcNameRefusal(NewArcRefusal):
    """The arc's name is not one folder name."""


class ReservedKeyRefusal(NewArcRefusal):
    """The key is the register's ``task_key``, or the no-arc handle letter."""


class KeyInUseRefusal(NewArcRefusal):
    """Another arc — open or closed, on some ref or in the working tree — holds the key."""


class ArcNameInUseRefusal(NewArcRefusal):
    """An arc folder of that name — in any case — already exists somewhere."""


class UnreadableArcRefusal(NewArcRefusal):
    """Some ``arc.yaml`` cannot be read, so it cannot be shown not to hold the key."""


class KeyInTrackedTextRefusal(NewArcRefusal):
    """Tracked text already spells ids the key would mint."""


# ---- the one entry point ----------------------------------------------------------------------------

def check_new_arc(key: object, name: object, *, register: Register, tracking_root: Path, store, project) -> None:
    """Raise the first refusal a new arc ``name`` keyed ``key`` meets (module doc, rules 1-4).
    ``store`` is the adapter over the repository holding the tracking files, ``project`` the one over
    the checkout whose tracked text is scanned — the same adapter while tracking lives in the repo."""
    refuse_malformed_key(key)
    refuse_malformed_name(name, register)
    refuse_reserved_key(key, register)
    scan = scan_arcs(store, Path(tracking_root) / register.layout.arcs)
    refuse_key_of_another_arc(key, scan)
    refuse_arc_name_in_use(name, scan)
    refuse_unreadable_arcs(key, scan)
    refuse_key_in_tracked_text(key, project)


# ---- the rules, each its own refusal ------------------------------------------------------------------

def refuse_malformed_key(key: object) -> None:
    try:
        validate_key(key)
    except ArcError as exc:
        raise MalformedKeyRefusal(f"{exc} — choose another key of that form") from exc


def refuse_malformed_name(name: object, register: Register) -> None:
    if register.version != 2:
        raise RegistryError(f"arcs need register schema 2; this register is schema {register.version}")
    try:
        arc_folder(register, name)
    except RegistryError as exc:
        raise MalformedArcNameRefusal(f"{exc} — choose another name") from exc


def refuse_reserved_key(key: str, register: Register) -> None:
    if key.casefold() == HANDLE_LETTER:
        raise ReservedKeyRefusal(
            f"key {key!r} is reserved: `{HANDLE_LETTER}` is the handle letter of sessions outside any "
            f"arc ({HANDLE_LETTER}141), in either case. Choose another key.")
    if key == register.task_key:
        raise ReservedKeyRefusal(
            f"key {key!r} is reserved: it is the register's task_key, the key of every task id filed "
            f"outside an arc — an arc keyed {key} would mint those same ids. Choose another key.")


def refuse_key_of_another_arc(key: str, scan: ArcScan) -> None:
    for record in scan.arcs:
        if record.meta.key == key:
            raise KeyInUseRefusal(
                f"key {key!r} is already the key of arc '{record.name}' ({_places(record.where)}) — a "
                f"key is never reused, a closed arc's included (ARC-D13): two arcs would mint the "
                f"same ids and handles. Choose another key. ({NOT_FETCHED}.)")


def refuse_arc_name_in_use(name: str, scan: ArcScan) -> None:
    for folder in scan.folders:
        if folder.name.casefold() == name.casefold():
            raise ArcNameInUseRefusal(
                f"arc name {name!r} is already taken by the arc folder '{folder.name}' "
                f"({_places(folder.where)}) — the folder is an arc's only name, so two arcs cannot "
                f"share one, nor differ by case alone (Windows and macOS would see one folder). Choose "
                f"another name; an arc that continues is bound to this branch, not started again. "
                f"({NOT_FETCHED}.)")


def refuse_unreadable_arcs(key: str, scan: ArcScan) -> None:
    for item in scan.unreadable:
        raise UnreadableArcRefusal(
            f"{item.file} ({_places(item.where)}) cannot be read: {item.reason} — it cannot be shown "
            f"NOT to hold key {key!r}. Fix or remove it there (a stale branch can be deleted; a "
            f"remote-tracking ref changes only when fetched), then try again. ({NOT_FETCHED}.)")


def refuse_key_in_tracked_text(key: str, project) -> None:
    hits = tracked_key_prefixes(project, key)
    if not hits:
        return
    shown = ", ".join(f"{hit.path}:{hit.line}" for hit in hits[:SHOWN_LINES])
    more = f", and {len(hits) - SHOWN_LINES} more" if len(hits) > SHOWN_LINES else ""
    lines = "line" if len(hits) == 1 else "lines"
    raise KeyInTrackedTextRefusal(
        f"key {key!r} already occurs as a `{key}-<number>` prefix on {len(hits)} tracked {lines}: "
        f"{shown}{more} — an arc keyed {key} would mint ids those lines already spell, and each would "
        f"become ambiguous (ARC-D13). Choose another key.")


def tracked_key_prefixes(project, key: str) -> List[KeyPrefixHit]:
    """Every tracked text line of the checkout holding a ``key-<digit>`` prefix, in ``git grep``'s
    order: one grep for ``key-[0-9]`` (a superset), kept where ``key_prefix_pattern`` finds it."""
    validate_key(key)  # the grep pattern is built from it: [A-Z0-9] only, nothing to escape
    pattern = key_prefix_pattern(key)
    return [KeyPrefixHit(path, line) for path, line, text in project.grep_tracked(f"{key}-[0-9]")
            if pattern.search(text)]


def _places(where: Sequence[str]) -> str:
    return ", ".join(where)


# ---- the reader -----------------------------------------------------------------------------------

@dataclass(frozen=True)
class _Sighting:
    """One arc folder in one place: its metadata, or why it cannot be read, or neither (no file)."""

    name: str
    where: str
    file: str
    meta: Optional[ArcMeta] = None
    reason: Optional[str] = None


def scan_arcs(git, arcs_folder: Path) -> ArcScan:
    """Every arc folder under ``arcs_folder`` (absolute) on every local branch and remote-tracking
    ref, and in the working tree — read, never fetched."""
    return _collated(_sightings_on_refs(git, arcs_folder) + _sightings_in_working_tree(arcs_folder))


def _sightings_on_refs(git, arcs_folder: Path) -> List[_Sighting]:
    folders = [(ref, path) for ref in git.branch_refs() for path in git.subfolders(ref, arcs_folder)]
    answers = git.read_objects([f"{ref}:{path}/{ARC_FILE}" for ref, path in folders])
    parsed: Dict[str, Tuple[Optional[ArcMeta], Optional[str]]] = {}  # by object id: each blob read once
    sightings = []
    for (ref, path), answer in zip(folders, answers):
        file = f"{path}/{ARC_FILE}"
        if answer is None:
            sightings.append(_Sighting(path.rsplit("/", 1)[-1], ref, file))
            continue
        oid, kind, content = answer
        if oid not in parsed:
            parsed[oid] = _read_blob(kind, content)
        sightings.append(_Sighting(path.rsplit("/", 1)[-1], ref, file, *parsed[oid]))
    return sightings


def _read_blob(kind: str, content: bytes) -> Tuple[Optional[ArcMeta], Optional[str]]:
    if kind != "blob":
        return None, f"it is a {kind}, not a file"
    try:
        text = content.decode(fileio.ENCODING)
    except UnicodeDecodeError as exc:
        return None, f"it is not UTF-8 text ({exc})"
    return _parsed(text.replace("\r\n", "\n").replace("\r", "\n"))


def _sightings_in_working_tree(arcs_folder: Path) -> List[_Sighting]:
    if not arcs_folder.is_dir():
        return []
    sightings = []
    for folder in sorted(entry for entry in arcs_folder.iterdir() if entry.is_dir()):
        file = folder / ARC_FILE
        if not file.is_file():
            sightings.append(_Sighting(folder.name, WORKING_TREE, str(file)))
            continue
        try:
            outcome = _parsed(fileio.read_text(file))
        except UnicodeDecodeError as exc:
            outcome = None, f"it is not UTF-8 text ({exc})"
        sightings.append(_Sighting(folder.name, WORKING_TREE, str(file), *outcome))
    return sightings


def _parsed(text: str) -> Tuple[Optional[ArcMeta], Optional[str]]:
    try:
        return parse_arc(text, source=ARC_FILE), None
    except ArcError as exc:
        return None, str(exc.__cause__ or exc)


def _collated(sightings: Iterable[_Sighting]) -> ArcScan:
    sightings = list(sightings)
    records = _grouped(((s.name, s.meta), s.where) for s in sightings if s.meta is not None)
    folders = _grouped((s.name, s.where) for s in sightings)
    unreadable = _grouped(((s.name, s.file, s.reason), s.where) for s in sightings if s.reason is not None)
    return ArcScan(
        arcs=tuple(sorted((ArcRecord(name, meta, where) for (name, meta), where in records.items()),
                          key=lambda record: (record.name, record.where))),
        folders=tuple(ArcFolder(name, where) for name, where in sorted(folders.items())),
        unreadable=tuple(UnreadableArc(name, file, where, reason)
                         for (name, file, reason), where in sorted(unreadable.items())),
    )


def _grouped(pairs: Iterable[Tuple[object, str]]) -> Dict[object, Tuple[str, ...]]:
    """Each key with every place it was seen: the working tree first, then refs in order, once each."""
    places: Dict[object, set] = {}
    for key, where in pairs:
        places.setdefault(key, set()).add(where)
    return {key: tuple(sorted(found, key=lambda where: (where != WORKING_TREE, where)))
            for key, found in places.items()}
