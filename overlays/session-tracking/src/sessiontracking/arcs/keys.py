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
   refused in a repository that says "GPT-5" (ARC-D13's measured case). Under an EXTERNAL tracking
   root (session-arcs step 3.4) the task files and entries live in the STORE, so the store's tracked
   text is grepped too, and the refusal names the repository of each line.

**Where arcs are read** (``refs_hold_arcs``, step 3.4): in-repo, on every ref and in the working tree;
under an external root, in the store's working tree only — the readers are told, never left to fail.
``check_new_arc`` takes the ``Roots`` and derives that, and how many repositories rule 4 greps, from them.

**What is SAID of where they were read** (T-175) follows that one answer, handed on as ``on_refs=``: the note a
refusal or a listing ends with (``note_of_what_was_read``) and the name a place is printed by
(``printed_places``). The folder's IDENTITY in the code is ``WORKING_TREE`` in both layouts — every comparison
uses it; only its printed name differs under an external root, where the folder is the store's.

``scan_arcs`` is also what ``st-arc list`` prints from: one ``ArcRecord`` per arc folder and
``arc.yaml`` CONTENT, naming every ref — and the working tree — that carries it; the unreadable ones
are reported, never raised, so one broken file does not hide every other arc.

Git is read through an injected adapter (``handoff.gitio.SubprocessGit``): ``branch_refs``,
``subfolders``, ``read_objects``, ``grep_tracked``. Paths are handed to it ABSOLUTE (the store seam).
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

from sessiontracking import fileio
from sessiontracking.arc import ArcError, ArcMeta, parse_arc, validate_key
from sessiontracking.handoff.gitio import name_on_disk
from sessiontracking.register.locator import key_prefix_pattern
from sessiontracking.register.schema import ARC_FILE, Register, RegistryError, arc_folder
from sessiontracking.roots import Roots

#: Where an arc seen on disk, not on a ref, is said to be.
WORKING_TREE = "working tree"
#: How that place is PRINTED where no ref holds an arc (an external root): the folder is the store's, not the
#: project's working tree. A printed name only (``printed_places``) — never compared with.
TRACKING_STORE = "tracking store"
#: The handle letter of sessions outside any arc (``s141``) — reserved in either case.
HANDLE_LETTER = "s"
#: How many tracked lines a KEY-N refusal names before it only counts.
SHOWN_LINES = 5
NOT_FETCHED = "refs are read as they are; nothing was fetched"
#: The note where no ref was read at all (an external root) — THE one definition (``note_of_what_was_read``;
#: ``lifecycle._uncommitted_in_the_store`` ends with it).
NO_BRANCH_READ = "No branch of the project holds tracking files under an external tracking root: none was read"
#: How a ``KEY-N`` refusal names the repository of a line when two are grepped (an external root).
IN_THE_PROJECT, IN_THE_STORE = "the project", "the tracking store"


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
    #: Which repository holds the line — named only when two are grepped (an external root).
    repository: Optional[str] = None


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

def check_new_arc(key: object, name: object, *, register: Register, roots: Roots, project, store) -> None:
    """Raise the first refusal a new arc ``name`` keyed ``key`` meets (module doc, rules 1-4).
    ``roots`` says where the tracking files are, and is the ONE input both layout decisions are taken
    from: whether refs hold arcs (``refs_hold_arcs``) and whether a second repository's text is scanned
    (``Roots.is_external``). ``project`` is the adapter over the checkout; ``store`` the one over the
    repository holding the tracking files — READ ONLY UNDER AN EXTERNAL ROOT, so in-repo no adapter
    handed in as ``store`` is grepped, and no caller can ask for refs to be read for a store's path."""
    refuse_malformed_key(key)
    refuse_malformed_name(name, register)
    refuse_reserved_key(key, register)
    on_refs = refs_hold_arcs(roots)  # asked ONCE: what is read, and what the three refusals below say of it
    scan = scan_arcs(project, roots.tracking / register.layout.arcs, on_refs=on_refs)
    refuse_key_of_another_arc(key, scan, on_refs=on_refs)
    refuse_arc_name_in_use(name, scan, on_refs=on_refs)
    refuse_unreadable_arcs(key, scan, on_refs=on_refs)
    refuse_key_in_tracked_text(key, roots=roots, project=project, store=store)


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


def refuse_key_of_another_arc(key: str, scan: ArcScan, *, on_refs: bool) -> None:
    for record in scan.arcs:
        if record.meta.key == key:
            raise KeyInUseRefusal(
                f"key {key!r} is already the key of arc '{record.name}' ({_places(record.where, on_refs=on_refs)}) "
                f"— a key is never reused, a closed arc's included (ARC-D13): two arcs would mint the "
                f"same ids and handles. Choose another key. ({note_of_what_was_read(on_refs=on_refs)}.)")


def refuse_arc_name_in_use(name: str, scan: ArcScan, *, on_refs: bool) -> None:
    for folder in scan.folders:
        if folder.name.casefold() == name.casefold():
            raise ArcNameInUseRefusal(
                f"arc name {name!r} is already taken by the arc folder '{folder.name}' "
                f"({_places(folder.where, on_refs=on_refs)}) — the folder is an arc's only name, so two arcs "
                f"cannot share one, nor differ by case alone (Windows and macOS would see one folder). Choose "
                f"another name; an arc that continues is bound to this branch, not started again. "
                f"({note_of_what_was_read(on_refs=on_refs)}.)")


def refuse_unreadable_arcs(key: str, scan: ArcScan, *, on_refs: bool) -> None:
    for item in scan.unreadable:
        raise UnreadableArcRefusal(
            f"{item.file} ({_places(item.where, on_refs=on_refs)}) cannot be read: {item.reason} — it cannot be "
            f"shown NOT to hold key {key!r}. {_how_to_mend_it(on_refs=on_refs)}, then try again. "
            f"({note_of_what_was_read(on_refs=on_refs)}.)")


def _how_to_mend_it(*, on_refs: bool) -> str:
    """What to do about an ``arc.yaml`` that cannot be read. Where refs were read it may be on a branch or a
    remote-tracking ref — and deleting a branch is the user's decision (their rule of 2026-12-08), so the reader
    is told to ask. Where none was (an external root) it is one file in the store."""
    if on_refs:
        return ("Fix or remove it there (a stale branch is the user's to delete — ask them; a remote-tracking "
                "ref changes only when fetched)")
    return "Fix the file and commit it in the store"


def refuse_key_in_tracked_text(key: str, *, roots: Roots, project, store) -> None:
    hits = key_prefixes_in_tracked_text(key, roots=roots, project=project, store=store)
    if not hits:
        return
    shown = ", ".join(_shown_hit(hit) for hit in hits[:SHOWN_LINES])
    more = f", and {len(hits) - SHOWN_LINES} more" if len(hits) > SHOWN_LINES else ""
    lines = "line" if len(hits) == 1 else "lines"
    raise KeyInTrackedTextRefusal(
        f"key {key!r} already occurs as a `{key}-<number>` prefix on {len(hits)} tracked {lines}: "
        f"{shown}{more} — an arc keyed {key} would mint ids those lines already spell, and each would "
        f"become ambiguous (ARC-D13). Choose another key.")


def key_prefixes_in_tracked_text(key: str, *, roots: Roots, project, store) -> List[KeyPrefixHit]:
    """``tracked_key_prefixes`` of every repository whose tracked text can spell the key's ids. In-repo
    that is the project alone — the task files and entries are committed with it: one grep, the hits
    unnamed, as before step 3.4, and ``store`` is not read. Under an EXTERNAL root (``Roots.is_external``)
    they are in the store, another repository: both are grepped, each hit naming its repository."""
    if not roots.is_external:
        return tracked_key_prefixes(project, key)
    return (_named(tracked_key_prefixes(project, key), IN_THE_PROJECT)
            + _named(tracked_key_prefixes(store, key), IN_THE_STORE))


def _named(hits: List[KeyPrefixHit], repository: str) -> List[KeyPrefixHit]:
    return [replace(hit, repository=repository) for hit in hits]


def _shown_hit(hit: KeyPrefixHit) -> str:
    """``docs/x.md:3``, and `` (in the tracking store)`` after it when the repository is named."""
    return f"{hit.path}:{hit.line}" + (f" (in {hit.repository})" if hit.repository else "")


def tracked_key_prefixes(project, key: str) -> List[KeyPrefixHit]:
    """Every tracked text line of the checkout holding a ``key-<digit>`` prefix, in ``git grep``'s
    order: one grep for ``key-[0-9]`` (a superset), kept where ``key_prefix_pattern`` finds it."""
    validate_key(key)  # the grep pattern is built from it: [A-Z0-9] only, nothing to escape
    pattern = key_prefix_pattern(key)
    return [KeyPrefixHit(path, line) for path, line, text in project.grep_tracked(f"{key}-[0-9]")
            if pattern.search(text)]


def _places(where: Sequence[str], *, on_refs: bool) -> str:
    return ", ".join(printed_places(where, on_refs=on_refs))


# ---- what is said of where the arcs were read (T-175) ---------------------------------------------------

def note_of_what_was_read(*, on_refs: bool) -> str:
    """The note a refusal or a listing ends with, on what the arcs were read from. ``on_refs`` is
    ``refs_hold_arcs``' answer, as the reader was given it: true, the refs were read as they are and nothing was
    fetched; false (an external root), no ref was read — none holds a tracking file."""
    return NOT_FETCHED if on_refs else NO_BRANCH_READ


def printed_places(where: Sequence[str], *, on_refs: bool) -> Tuple[str, ...]:
    """``where`` as a command PRINTS it: a ref by its own name, and the folder — ``WORKING_TREE`` in the code,
    whatever the layout — as the working tree where refs hold arcs (``on_refs``), as ``TRACKING_STORE`` where
    none does. For printing only: every comparison keeps ``WORKING_TREE``."""
    folder = WORKING_TREE if on_refs else TRACKING_STORE
    return tuple(folder if place == WORKING_TREE else place for place in where)


# ---- the reader -----------------------------------------------------------------------------------

@dataclass(frozen=True)
class _Sighting:
    """One arc folder in one place: its metadata, or why it cannot be read, or neither (no file)."""

    name: str
    where: str
    file: str
    meta: Optional[ArcMeta] = None
    reason: Optional[str] = None


def refs_hold_arcs(roots: Roots) -> bool:
    """Whether a ref of the project can hold an arc's record — THE one answer ``st-arc`` takes wherever
    it would read arcs on refs, so its readers cannot disagree: ``scan_arcs`` is given it as ``on_refs=``
    (by ``check_new_arc`` and ``lifecycle.Checkout.scan``), and ``lifecycle._news_elsewhere`` does not ask
    AB-D23's question (``elsewhere.news_elsewhere``, over ``records_on_refs``) when it is false. (The
    handoff decides the same from ``Roots.is_external`` itself, in ``schema2.resolve``; ``resume/`` asks
    this function once per schema-2 summary, in ``resume.cli``, and carries the answer to its readers.)

    In-repo the tracking files are committed with the project: every ref carries its own record of each arc, read
    in the folder THIS checkout uses (a ref keeping them in the other is not read; AB-D33). Externally (AB-D25) they
    live in the store's ONE folder: no ref of the project holds a tracking file, and the store's own
    refs are not places an arc lives (one folder, one record of each arc) — so the working tree is the
    only place read. Decided here from the roots, never learnt by catching the ``StoreError`` a store
    path raises in the project's adapter."""
    return not roots.is_external


def arc_name_as_its_folder_spells(roots: Roots, register: Register, name: str) -> str:
    """THE arc's name as its folder spells it (T-194, AB-D31 (4)) — what a command handed an arc's name carries
    from the moment it knows the folder exists: into its commit subjects, its answers and its sentences. The name
    the register's arcs folder under the tracking root lists for the entry ``name``: ``name`` itself when it is
    listed exactly, else the ONE listed name that differs in letter case alone and is the same directory entry
    (``gitio.name_on_disk``, by identity — on a disk that tells letter case apart ``ALPHA`` is another arc and
    keeps its spelling) — and only when that entry is a FOLDER: an arc is named by its folder, so a FILE ``Beta``
    does not rename a typed ``beta`` (the second review's D1). As TYPED when no folder answers to it — the "no such
    arc" refusals quote what was typed — and under register schema 1, which has no arcs folder. An arc that is not
    in the working tree (one read from a ref) keeps the typed name too: only the folder on disk is asked. No git
    process; the folder is listed once."""
    if register.layout is None:
        return name
    arcs = roots.tracking / register.layout.arcs
    listed = name_on_disk(arcs, name)
    return listed if (arcs / listed).is_dir() else name


def scan_arcs(git, arcs_folder: Path, *, on_refs: bool = True) -> ArcScan:
    """Every arc folder under ``arcs_folder`` (absolute) on every local branch and remote-tracking
    ref, and in the working tree — read, never fetched. With ``on_refs`` false (``refs_hold_arcs``:
    an external root) the working tree alone, and ``git`` is not asked."""
    on_refs_seen = _sightings_on_refs(git, arcs_folder) if on_refs else []
    return _collated(on_refs_seen + _sightings_in_working_tree(arcs_folder))


def _sightings_on_refs(git, arcs_folder: Path) -> List[_Sighting]:
    folders = git.subfolders(git.branch_refs(), arcs_folder)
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
    return _parsed(text)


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
