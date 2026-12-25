"""What a sync tool's conflicted copy IS, and which there are — `sessiontracking.conflicts` (session-arcs step
3.3; ARC-D10, AB-D28).

**Written in the executable-spec style (`docs/patterns/test-authoring-executable-spec.md`), triaged per test:**
every family here is state -> verdict, so there is no `given_ / when_ / then_`: builder nouns make a tracking
root (`a_tracking_root(holding=…)`), and ONE verdict predicate per question reads it — `it_owns`,
`its_copies_are`, `the_copies_beside`. The structural one-offs (the sentences' wording, git not started, the
adapter's own question) are imperative and say so. Real git throughout: whether a file is tracked is git's
answer, never a fake's. What the commands DO about a copy is tests/test_conflicted_copies.py.

**Letter case needs a case-INSENSITIVE filesystem**: the folders named by `$ST_TEST_CASE_INSENSITIVE_DIRS`, else
pytest's own temporary folder and `/mnt/i/workspaces/tmp`, as in tests/test_project_identity.py. Where there is none
those tests skip; each removes the one folder it makes there.
"""

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

from sessiontracking import conflicts
from sessiontracking.conflicts import (
    NO_ARC_SESSIONS, SHARED, ConflictedCopy, CopiesUnknown, arc_owner, conflicted_copies, copies_beside, is_copy_name,
    owned_files, owner_of_arc, owners_a_handoff_uses, partition, refusal_sentence, warning_sentence, warnings_of,
)
from sessiontracking.gitenv import git_environment
from sessiontracking.handoff import gitio
from sessiontracking.handoff.gitio import StoreError, SubprocessGit
from sessiontracking.register import Layout, Register
from sessiontracking.roots import folder_identity

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="git not available")


# ---- builder nouns -----------------------------------------------------------------------------------

def _role(scope: str, file: str) -> dict:
    return {"scope": scope, "file": file, "locator": {"type": "ref_block", "key": "k"}, "write_mode": "replace"}


#: Two roles own files whose names look like copies of another's: `tasks-archive.md`, `context-notes.md`.
REGISTER = Register({
    "status": _role("shared", "context.md"), "notes": _role("shared", "context-notes.md"),
    "tasks": _role("shared", "tasks.md"), "archive": _role("shared", "tasks-archive.md"),
    "guide": _role("shared", "docs/guide.md"),
    "arc-status": _role("arc", "arcs/{arc}/context.md"), "arc-tasks": _role("arc", "arcs/{arc}/tasks.md"),
}, version=2)
#: The shared files of that register, in its order.
SHARED_FILES = ["context.md", "context-notes.md", "tasks.md", "tasks-archive.md", "docs/guide.md"]
ALPHA, BETA = "alpha", "beta"


def _git(root: Path, *args: str) -> None:
    env = {**git_environment(), "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1", "GIT_AUTHOR_NAME": "t",
           "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}
    done = subprocess.run(["git", "--literal-pathspecs", *args], cwd=root, capture_output=True, encoding="utf-8", env=env)
    assert done.returncode == 0, f"git {args}: {done.stderr}"


def a_tracking_root(tmp_path: Path, *, holding=(), staged=(), committed=(), ignoring=(), a_repository=True) -> Path:
    """A tracking root with a file at each path named: ``holding`` is untracked, ``staged`` in git's index only,
    ``committed`` in its HEAD; ``ignoring`` are `.gitignore` patterns."""
    root = tmp_path / "root"
    root.mkdir()
    for rel in (*holding, *staged, *committed):
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_bytes(os.fsencode(f"{rel}\n"))
    if ignoring:
        (root / ".gitignore").write_text("".join(f"{pattern}\n" for pattern in ignoring), encoding="utf-8")
    if a_repository:
        _git(root, "init", "-q")
        if committed:
            _git(root, "add", "--", *committed)
            _git(root, "commit", "-q", "-m", "files")
        if staged:
            _git(root, "add", "--", *staged)
    return root


def _is_case_insensitive(folder: Path) -> bool:
    """Asked of a throwaway folder made in ``folder``, which is removed."""
    with tempfile.TemporaryDirectory(prefix="st-33-case.", dir=folder) as throwaway:
        return (folder / Path(throwaway).name.upper()).is_dir()


@pytest.fixture
def case_insensitive_base(tmp_path):
    """A new folder where a name in another letter case is the same file — removed, with what the test built in it,
    when the test ends — or a SKIP (see the module doc)."""
    named = os.environ.get("ST_TEST_CASE_INSENSITIVE_DIRS")
    candidates = ([tmp_path, Path("/mnt/i/workspaces/tmp")] if named is None
                  else [Path(folder) for folder in named.split(os.pathsep) if folder])
    found = next((folder for folder in candidates if folder.is_dir() and _is_case_insensitive(folder)), None)
    if found is None:
        pytest.skip("no case-insensitive filesystem (set ST_TEST_CASE_INSENSITIVE_DIRS to a folder on one)")
    with tempfile.TemporaryDirectory(prefix="st-33-case.", dir=found) as base:
        yield Path(base)


def a_letter_case_register(arcs: str) -> Register:
    """One whose arcs folder is spelled ``arcs``."""
    return Register({"status": _role("shared", "context.md"), "tasks": _role("shared", "tasks.md"),
                     "ignored": _role("shared", "ignored.md"),
                     "arc-status": _role("arc", f"{arcs}/{{arc}}/context.md")}, version=2, layout=Layout(arcs=arcs))


def a_project_git_spells_otherwise(base: Path) -> Path:
    """A repository ``base/proj`` whose `.claude` holds two files git tracks — `tasks-Archive.md`, committed as
    `tasks-archive.md`, and `arcs/alpha/context-old.md` — and three it does not, one of them named in
    `.git/info/exclude`: `context-LAPTOP.md`, `arcs/alpha/context (1).md`, `ignored-LAPTOP.md`."""
    project = base / "proj"
    root = project / ".claude"
    (root / "arcs" / "alpha").mkdir(parents=True)
    tracked = ["tasks-archive.md", "arcs/alpha/context-old.md"]
    for rel in (*tracked, "context-LAPTOP.md", "arcs/alpha/context (1).md", "ignored-LAPTOP.md"):
        (root / rel).write_text("x\n", encoding="utf-8")
    _git(project, "init", "-q")
    (project / ".git" / "info" / "exclude").write_text("ignored-LAPTOP.md\n", encoding="utf-8")
    _git(project, "add", "--", *(f".claude/{rel}" for rel in tracked))
    _git(project, "commit", "-q", "-m", "files")
    (root / "tasks-archive.md").rename(root / "on-its-way")
    (root / "on-its-way").rename(root / "tasks-Archive.md")
    return project


def a_copy(name: str, of: str, owner=SHARED) -> ConflictedCopy:
    return ConflictedCopy(Path("/r") / name, Path("/r") / of, owner)


# ---- verdicts ----------------------------------------------------------------------------------------

def _below(root: Path, path: Path) -> str:
    return path.relative_to(root).as_posix()


def it_owns(root: Path, expected: list) -> None:
    """The owned files are EXACTLY ``expected``, in order: ``(path below the root, owner)``."""
    assert [(_below(root, file.path), file.owner) for file in owned_files(root, REGISTER)] == expected


def its_copies_are(root: Path, expected: list) -> None:
    """The copies found are EXACTLY ``expected``, in order: ``(copy, what it is a copy of, owner)``."""
    found = conflicted_copies(root, REGISTER)
    assert [(_below(root, copy.path), _below(root, copy.original), copy.owner) for copy in found] == expected


def the_copies_beside(root: Path, original: str) -> list:
    """The copies of the ONE owned file ``original``, by path below the root."""
    return [_below(root, copy.path) for copy in copies_beside(root, REGISTER, root / original)]


# ---- the name ----------------------------------------------------------------------------------------

COPY_NAMES = {
    "onedrive": ("context-LAPTOP.md", "context.md"),
    "onedrive-entry": ("003-fix-x-LAPTOP.md", "003-fix-x.md"),
    "dropbox": ("context (Ann's conflicted copy 2026-12-12).md", "context.md"),
    "syncthing": ("context.sync-conflict-20261212-101010-ABCDEFG.md", "context.md"),
    "browser-number": ("context (1).md", "context.md"),
    "no-space-number": ("context(1).md", "context.md"),
    "windows": ("context - Copy.md", "context.md"),
    "underscore": ("context_old.md", "context.md"),
    "arc-record": ("arc-LAPTOP.yaml", "arc.yaml"),
    "no-extension": ("LATEST-LAPTOP", "LATEST"),
    "no-extension-dot": ("LATEST.old", "LATEST"),
    "dotted-stem": ("context.v2-PC.md", "context.v2.md"),
    "shortest": ("context-a.md", "context.md"),
    "entry-without-a-title": ("003 (1).md", "003.md"),
}
NEAR_MISSES = {
    "itself": ("context.md", "context.md"),
    "no-separator": ("contextual.md", "context.md"),
    "a-character-that-is-no-separator": ("context~old.md", "context.md"),
    "unrelated": ("notes.md", "context.md"),
    "other-extension": ("context-LAPTOP.txt", "context.md"),
    "nothing-after-the-separator": ("context-.md", "context.md"),
    "temporary-file": ("context.md.st-tmp", "context.md"),
    "temporary-file-no-extension": ("LATEST.st-tmp", "LATEST"),
    "other-case": ("Context-LAPTOP.md", "context.md"),
    "other-case-extension": ("context-LAPTOP.MD", "context.md"),
    "longer-prefix": ("my-context-LAPTOP.md", "context.md"),
    "the-original-of-a-copy": ("context.md", "context-LAPTOP.md"),
    "no-extension-no-separator": ("LATESTS", "LATEST"),
}


@pytest.mark.parametrize(
    "name, owned, expected",
    [pytest.param(*names, True, id=case) for case, names in COPY_NAMES.items()]
    + [pytest.param(*names, False, id=case) for case, names in NEAR_MISSES.items()])
def test_a_name_is_a_copy_only_with_the_stem_a_separator_more_and_the_same_extension(name, owned, expected):
    """The shape covers the tools' documented names without knowing which tool is in use."""
    assert is_copy_name(name, owned) is expected


# ---- the owned files ---------------------------------------------------------------------------------

def test_the_owned_files_are_the_shared_ones_then_the_no_arc_sessions_then_each_arcs_by_name(tmp_path):
    """A file a role names is owned though it does not exist; an entry is one that does. The two configuration
    files are not owned, and a folder whose name cannot be an arc's is passed over."""
    root = a_tracking_root(tmp_path, holding=[
        "sessions/001-first.md", "sessions/readme.md", "arcs/beta/sessions/002-second.md",
        "arcs/beta/sessions/drafts/003-no.md", "arcs/alpha/arc.yaml", "arcs/not{an}arc/context.md",
        "handoff/registry.yaml", "resume.yaml"])

    it_owns(root, [
        *((file, SHARED) for file in SHARED_FILES),
        ("sessions/LATEST", NO_ARC_SESSIONS),
        ("sessions/001-first.md", NO_ARC_SESSIONS),
        ("arcs/alpha/context.md", arc_owner(ALPHA)),
        ("arcs/alpha/tasks.md", arc_owner(ALPHA)),
        ("arcs/alpha/arc.yaml", arc_owner(ALPHA)),
        ("arcs/beta/context.md", arc_owner(BETA)),
        ("arcs/beta/tasks.md", arc_owner(BETA)),
        ("arcs/beta/arc.yaml", arc_owner(BETA)),
        ("arcs/beta/sessions/002-second.md", arc_owner(BETA)),
    ])


# ---- which copies there are --------------------------------------------------------------------------

def test_every_copy_is_found_shared_first_then_the_sessions_then_the_arcs_by_name(tmp_path):
    """A copy is a FILE beside its original, whether or not that original exists."""
    root = a_tracking_root(tmp_path, holding=[
        "arcs/beta/tasks-PC.md", "arcs/alpha/sessions/001-a (1).md", "arcs/alpha/sessions/001-a.md",
        "arcs/alpha/arc-PC.yaml", "sessions/LATEST-PC", "sessions/004-d.md", "sessions/004-d-PC.md", "tasks-PC.md",
        "docs/guide-PC.md", "context-PC.md", "notes.md", "arcs/alpha/contextual.md", "docs/context-PC.md",
        "arcs/context-PC.md", "tasks-old.md/a-file-in-a-folder.md"])

    its_copies_are(root, [
        ("context-PC.md", "context.md", SHARED),
        ("docs/guide-PC.md", "docs/guide.md", SHARED),
        ("tasks-PC.md", "tasks.md", SHARED),
        ("sessions/004-d-PC.md", "sessions/004-d.md", NO_ARC_SESSIONS),
        ("sessions/LATEST-PC", "sessions/LATEST", NO_ARC_SESSIONS),
        ("arcs/alpha/arc-PC.yaml", "arcs/alpha/arc.yaml", arc_owner(ALPHA)),
        ("arcs/alpha/sessions/001-a (1).md", "arcs/alpha/sessions/001-a.md", arc_owner(ALPHA)),
        ("arcs/beta/tasks-PC.md", "arcs/beta/tasks.md", arc_owner(BETA)),
    ])


@pytest.mark.parametrize("holding, expected", [
    pytest.param(("context-notes.md", "tasks-archive.md"), [], id="an-owned-file-is-no-copy"),
    pytest.param(("context-notes-PC.md",), [("context-notes-PC.md", "context-notes.md", SHARED)],
                 id="the-closest-owned-file"),
    pytest.param(("sessions/003-a.md", "sessions/003-a-PC.md"),
                 [("sessions/003-a-PC.md", "sessions/003-a.md", NO_ARC_SESSIONS)],
                 id="an-entrys-copy-is-an-entry-too"),
    pytest.param(("sessions/003-a.md", "sessions/003-a-PC.md", "sessions/003-a-PC-2.md"),
                 [("sessions/003-a-PC-2.md", "sessions/003-a.md", NO_ARC_SESSIONS),
                  ("sessions/003-a-PC.md", "sessions/003-a.md", NO_ARC_SESSIONS)],
                 id="two-copies-of-one-entry"),
    pytest.param(("sessions/003-a.md", "sessions/004-a-b.md"), [], id="two-entries-of-two-sessions"),
])
def test_a_name_that_matches_more_than_one_owned_file_has_one_original(tmp_path, holding, expected):
    """A file a role owns is never a copy; a copied entry carries its number, so it looks like an entry."""
    its_copies_are(a_tracking_root(tmp_path, holding=holding), expected)


@pytest.mark.parametrize("world, expected", [
    pytest.param({"committed": ("sessions/001-first.md", "sessions/001-first-steps.md"),
                  "holding": ("sessions/001-first-steps-LAPTOP.md",)},
                 [("sessions/001-first-steps-LAPTOP.md", "sessions/001-first-steps.md")], id="a-tracked-entry"),
    pytest.param({"committed": ("sessions/003-a.md",),
                  "holding": ("sessions/003-a-PC.md", "sessions/003-a-PC-2.md")},
                 [("sessions/003-a-PC-2.md", "sessions/003-a.md"), ("sessions/003-a-PC.md", "sessions/003-a.md")],
                 id="not-another-copy"),
    pytest.param({"committed": ("sessions/003.md",), "holding": ("sessions/003 (1).md",)},
                 [("sessions/003 (1).md", "sessions/003.md")], id="an-entry-without-a-title"),
])
def test_the_original_is_the_longest_name_that_is_no_copy_itself(tmp_path, world, expected):
    """What the advice makes of a wrong name: one session's text put in another's entry."""
    root = a_tracking_root(tmp_path, **world)
    its_copies_are(root, [(copy, original, NO_ARC_SESSIONS) for copy, original in expected])


def test_a_register_of_schema_1_has_no_copy(tmp_path):
    """AB-D25 (3): the check is schema 2's, and the finders are the one place that says so."""
    root = a_tracking_root(tmp_path, holding=("context.md", "context-PC.md"))
    register = Register({"status": {"file": "context.md", "locator": {"type": "ref_block", "key": "k"},
                                    "write_mode": "replace"}}, version=1)

    assert conflicted_copies(root, register) == []
    assert copies_beside(root, register, root / "context.md") == []


@pytest.mark.parametrize("world, is_a_copy", [
    pytest.param({"holding": ("context-PC.md",)}, True, id="untracked"),
    pytest.param({"committed": ("context.md", "context-PC.md")}, False, id="committed"),
    pytest.param({"staged": ("context-PC.md",)}, False, id="staged"),
    pytest.param({"holding": ("context-PC.md",), "ignoring": ("*-PC.md",)}, True, id="ignored-by-gitignore"),
])
def test_a_file_git_tracks_is_no_copy_and_one_it_ignores_still_is(tmp_path, world, is_a_copy):
    """Someone who commits a file, or stages it, says it is theirs (AB-D28 (2)); both finders agree."""
    root = a_tracking_root(tmp_path, **{"committed": ("context.md",), **world})

    its_copies_are(root, [("context-PC.md", "context.md", SHARED)] if is_a_copy else [])
    assert the_copies_beside(root, "context.md") == (["context-PC.md"] if is_a_copy else [])


@pytest.mark.parametrize("root, arcs", [
    pytest.param(".claude", "arcs", id="as-git-spells-them"),
    pytest.param(".CLAUDE", "arcs", id="the-root-in-another-case"),
    pytest.param(".claude", "Arcs", id="the-arcs-folder-in-another-case"),
])
def test_a_file_git_tracks_is_no_copy_however_its_path_is_spelled(case_insensitive_base, root, arcs):
    """Five files, three spellings: the two git tracks are no copies, the three it does not track are."""
    tracking = a_project_git_spells_otherwise(case_insensitive_base) / root
    found = conflicted_copies(tracking, a_letter_case_register(arcs))
    assert [_below(tracking, copy.path) for copy in found] == [
        "context-LAPTOP.md", "ignored-LAPTOP.md", f"{arcs}/alpha/context (1).md"]


def test_a_tracked_file_of_the_same_name_excuses_no_copy_in_another_folder(tmp_path):
    """Nor does a tracked name that differs in letter case alone, where the disk holds two files — be one of them a
    symlink to the other."""
    root = a_tracking_root(tmp_path, holding=("arcs/alpha/context-old.md",), committed=(
        "context.md", "arcs/beta/context-old.md", "context-laptop.md", "tasks-laptop.md"))
    if (root / "context-LAPTOP.md").exists():
        pytest.skip("this disk does not tell letter case apart")
    (root / "context-LAPTOP.md").write_text("x\n", encoding="utf-8")
    (root / "tasks-LAPTOP.md").symlink_to(root / "tasks-laptop.md")

    its_copies_are(root, [("context-LAPTOP.md", "context.md", SHARED),
                          ("tasks-LAPTOP.md", "tasks.md", SHARED),
                          ("arcs/alpha/context-old.md", "arcs/alpha/context.md", arc_owner(ALPHA))])


def test_an_arc_and_its_file_are_known_by_what_they_are_on_disk_not_by_their_spelling(case_insensitive_base):
    """`--arc Alpha` is the folder `alpha` there; a name no folder has stays as it was given."""
    root = a_tracking_root(case_insensitive_base, holding=(
        "arcs/alpha/context.md", "arcs/alpha/context-PC.md", "arcs/beta/context-PC.md"))
    copies = conflicted_copies(root, REGISTER)

    assert the_copies_beside(root, "arcs/Alpha/context.md") == ["arcs/alpha/context-PC.md"]
    assert [owner_of_arc(arc, copies, root, REGISTER) for arc in ("Alpha", ALPHA, "gamma")] == [
        arc_owner(ALPHA), arc_owner(ALPHA), arc_owner("gamma")]


def test_a_name_is_compared_only_with_the_entries_that_carry_its_number(tmp_path, monkeypatch):
    """A structural one-off on the cost: with an entry per session, comparing every name with every entry was felt.
    Of the 61 names 59 meet one entry, and the two numbered 7 meet two."""
    entries = [f"sessions/{number:03d}-a-title.md" for number in range(1, 61)]
    root = a_tracking_root(tmp_path, holding=(*entries, "sessions/007-a-title-PC.md"))
    compared = []
    monkeypatch.setattr(conflicts, "is_copy_name",
                        lambda name, owned: (compared.append((name, owned)), is_copy_name(name, owned))[1])

    its_copies_are(root, [("sessions/007-a-title-PC.md", "sessions/007-a-title.md", NO_ARC_SESSIONS)])

    with_entries = [(name, owned) for name, owned in compared if owned[0].isdigit()]
    assert all(name[:3] == owned[:3] for name, owned in with_entries)
    assert len(with_entries) == 59 + 2 * 2


def test_beside_one_owned_file_only_its_own_copies_are_found(tmp_path):
    """Not the closest match's, not another file's, not another folder's."""
    root = a_tracking_root(tmp_path, holding=(
        "context-PC.md", "context (1).md", "context-notes-PC.md", "tasks-PC.md", "arcs/alpha/context-PC.md"))

    assert the_copies_beside(root, "context.md") == ["context (1).md", "context-PC.md"]
    assert the_copies_beside(root, "context-notes.md") == ["context-notes-PC.md"]
    assert the_copies_beside(root, "arcs/alpha/context.md") == ["arcs/alpha/context-PC.md"]
    assert the_copies_beside(root, "docs/guide.md") == []


# ---- what git is asked -------------------------------------------------------------------------------

@pytest.mark.parametrize("holding, questions", [
    pytest.param((), 0, id="no-file-at-all"),
    pytest.param(("context.md", "contextual.md", "notes.md", "context.md.st-tmp"), 0, id="only-near-misses"),
    pytest.param(("context-PC.md", "context (1).md"), 1, id="two-copies"),
])
def test_git_is_asked_once_and_only_when_a_name_matches(tmp_path, monkeypatch, holding, questions):
    """A structural one-off: the adapter is asked one question, however many names match. (How many PROCESSES a
    command then starts is counted in tests/test_conflicted_copies.py.)"""
    asked = []

    class CountingGit(SubprocessGit):
        def tracked(self, paths):
            asked.append(list(paths))
            return super().tracked(asked[-1])

    monkeypatch.setattr(conflicts, "SubprocessGit", CountingGit)
    root = a_tracking_root(tmp_path, holding=holding)

    conflicted_copies(root, REGISTER)
    assert len(asked) == questions
    copies_beside(root, REGISTER, root / "context.md")
    assert len(asked) == 2 * questions


@pytest.mark.parametrize("finder", [
    pytest.param(lambda root: conflicted_copies(root, REGISTER), id="every-copy"),
    pytest.param(lambda root: copies_beside(root, REGISTER, root / "context.md"), id="beside-one-file"),
])
def test_what_git_cannot_answer_is_raised_and_never_read_as_untracked(tmp_path, finder):
    """The message names the file asked about and carries git's own words."""
    root = a_tracking_root(tmp_path, holding=("context-PC.md",), a_repository=False)

    with pytest.raises(CopiesUnknown) as raised:
        finder(root)
    assert str(root / "context-PC.md") in str(raised.value) and "not a git repository" in str(raised.value)


def test_beside_one_file_git_is_not_asked_about_another_files_copy(tmp_path):
    """What it cannot answer there is not this file's to report."""
    root = a_tracking_root(tmp_path, holding=("tasks-PC.md", "context-notes-PC.md"), a_repository=False)
    assert the_copies_beside(root, "docs/guide.md") == []


@pytest.mark.skipif(not hasattr(os, "geteuid") or os.geteuid() == 0, reason="the superuser lists every folder")
@pytest.mark.parametrize("folder", ["arcs/beta/sessions", "arcs"])
def test_a_folder_that_cannot_be_listed_shows_no_copy_and_hides_none_elsewhere(tmp_path, folder):
    """Nothing is known to lie in it; every other folder is searched as ever."""
    root = a_tracking_root(tmp_path, holding=("arcs/beta/sessions/001-a.md", "arcs/beta/sessions/001-a-PC.md",
                                              "context-PC.md"))
    unlisted = root / folder
    unlisted.chmod(0o000)
    try:
        its_copies_are(root, [("context-PC.md", "context.md", SHARED)])
    finally:
        unlisted.chmod(0o755)


def test_the_adapter_takes_each_name_literally_and_answers_for_gits_index(tmp_path):
    """A structural one-off on `SubprocessGit.tracked`: a leading `:` is no pathspec magic, a symlink to a tracked
    file is not tracked itself, and an adapter rooted below the top answers for the same index."""
    root = a_tracking_root(tmp_path, committed=("context-1.md", "docs/guide-PC.md", ":odd-PC.md"),
                           staged=("tasks-PC.md",), holding=("context-[1].md", "docs/other.md"))
    (root / "link-PC.md").symlink_to(root / "context-1.md")
    known = {root / "context-1.md", root / "docs" / "guide-PC.md", root / ":odd-PC.md", root / "tasks-PC.md"}
    unknown = {root / "context-[1].md", root / "docs" / "other.md", root / "link-PC.md"}

    assert SubprocessGit(root).tracked(known | unknown) == known
    assert SubprocessGit(root).tracked(unknown) == set()
    assert SubprocessGit(root / "docs").tracked([root / "docs" / "guide-PC.md"]) == {root / "docs" / "guide-PC.md"}
    with pytest.raises(StoreError):
        SubprocessGit(root).tracked([Path("context-1.md")])


@pytest.mark.skipif(sys.platform == "win32", reason="these characters are no part of a file name there")
def test_the_adapter_finds_a_tracked_name_whatever_it_holds_and_no_file_outside_its_repository(tmp_path, monkeypatch):
    """A structural one-off on `SubprocessGit.tracked`, each path asked alone, or one name's pattern would find the
    next: no character of a name is a pattern, whatever the environment says of pathspecs; a file outside the
    repository is an answer, not an error."""
    monkeypatch.setenv("GIT_LITERAL_PATHSPECS", "1")
    odd = ("context-[1].md", "context-*.md", "context-?.md", r"context-\.md", "context (Ann's).md")
    root = a_tracking_root(tmp_path, committed=odd, holding=("context-1.md",))
    outside = tmp_path / "context-[1].md"
    outside.write_text("x\n", encoding="utf-8")

    asked = [*(root / name for name in odd), root / "context-1.md", outside]

    assert [path for path in asked if SubprocessGit(root).tracked([path])] == [root / name for name in odd]


def test_the_disk_is_asked_about_a_folder_once_and_only_where_git_spells_a_path_otherwise(tmp_path, monkeypatch):
    """A structural one-off on the cost: every arc may keep committed files of one name, and asking the disk about
    each pair of them was felt (20 arcs: a summary of 0.8 s took 2.1)."""
    names = [f"arcs/arc-{number:02d}/{name}" for number in range(12) for name in ("context-old.md", "tasks-old.md")]
    root = a_tracking_root(tmp_path, committed=names)
    otherwise = tmp_path / "the-same-root"
    otherwise.symlink_to(root, target_is_directory=True)
    asked = []
    monkeypatch.setattr(gitio, "folder_identity", lambda path: (asked.append(path), folder_identity(path))[1])

    assert SubprocessGit(root).tracked(root / name for name in names) == {root / name for name in names}
    assert asked == []
    assert SubprocessGit(root).tracked(otherwise / name for name in names) == {otherwise / name for name in names}
    assert len(asked) == 12 + 12, "each folder once as git spells it, and once as the caller does"


# ---- whom a copy stops -------------------------------------------------------------------------------

OF_SHARED = a_copy("context-PC.md", "context.md", SHARED)
OF_SHARED_TASKS = a_copy("tasks-PC.md", "tasks.md", SHARED)
OF_NO_ARC = a_copy("sessions/LATEST-PC", "sessions/LATEST", NO_ARC_SESSIONS)
OF_ALPHA = a_copy("arcs/alpha/arc-PC.yaml", "arcs/alpha/arc.yaml", arc_owner(ALPHA))
OF_BETA = a_copy("arcs/beta/context-PC.md", "arcs/beta/context.md", arc_owner(BETA))
ALL_COPIES = [OF_SHARED, OF_SHARED_TASKS, OF_NO_ARC, OF_ALPHA, OF_BETA]


def _used_by_a_handoff_for(arc) -> tuple:
    return owners_a_handoff_uses(arc, ALL_COPIES, Path("/r"), REGISTER)


@pytest.mark.parametrize("uses, refusing", [
    pytest.param({"owners": _used_by_a_handoff_for(ALPHA)}, [OF_SHARED, OF_SHARED_TASKS, OF_ALPHA],
                 id="a-handoff-for-alpha"),
    pytest.param({"owners": _used_by_a_handoff_for(None)}, [OF_SHARED, OF_SHARED_TASKS, OF_NO_ARC],
                 id="a-handoff-outside-any-arc"),
    pytest.param({"files": [Path("/r/tasks.md")]}, [OF_SHARED_TASKS], id="one-file"),
    pytest.param({"owners": [arc_owner(BETA)], "files": [Path("/r/context.md")]}, [OF_SHARED, OF_BETA],
                 id="an-arc-and-one-file"),
    pytest.param({}, [], id="nothing"),
])
def test_a_copy_refuses_the_command_that_uses_its_original(uses, refusing):
    """The copies that refuse are EXACTLY ``refusing``; every other one is the second half, in order."""
    assert partition(ALL_COPIES, **uses) == (refusing, [copy for copy in ALL_COPIES if copy not in refusing])


# ---- what is said ------------------------------------------------------------------------------------

FIVE_COPIES = [a_copy("a-PC.md", "a.md"), a_copy("b-PC.md", "b.md", arc_owner(BETA)),
               a_copy("c-PC.md", "c.md", NO_ARC_SESSIONS), a_copy("d-PC.md", "d.md"), a_copy("e-PC.md", "e.md")]
#: What every sentence tells its reader, whatever the copies.
THE_CHOICE_IS_THE_USERS = ("keeps both versions", "cannot tell which is right", "Ask the user which version is right",
                           "put it in the owned file and commit that", "move the copy out of the folder",
                           "commit the copy itself")


@pytest.mark.parametrize("copies, said, unsaid", [
    pytest.param(FIVE_COPIES[:1], ("1 conflicted copy ", "/r/a-PC.md is a copy of /r/a.md"), (" more",), id="one"),
    pytest.param(FIVE_COPIES[:3], ("3 conflicted copies", "/r/c-PC.md is a copy of /r/c.md"), (" more",), id="three"),
    pytest.param(FIVE_COPIES, ("5 conflicted copies", "/r/c-PC.md is a copy of /r/c.md", "and 2 more"),
                 ("/r/d-PC.md", "/r/e-PC.md"), id="five"),
])
def test_each_sentence_names_the_copies_and_hands_the_choice_to_the_user(copies, said, unsaid):
    """On one line, the first three named and the rest counted — and never a word about deleting."""
    for sentence in (refusal_sentence(copies), warning_sentence(copies)):
        assert all(words in sentence for words in (*said, *THE_CHOICE_IS_THE_USERS)), sentence
        assert not any(words in sentence.lower() for words in ("delete", "remove", "\n")), sentence
        assert not any(words in sentence for words in unsaid), sentence


def test_only_a_warning_says_whose_files_they_are_and_no_copy_gives_no_warning():
    """A refused command uses every file it names; a warning's reader must know which handoff is stopped."""
    copies = FIVE_COPIES[:3]
    whose = ("/r/a.md (shared)", "/r/b.md (arc 'beta')", "/r/c.md (the sessions outside any arc)")

    assert all(words in warning_sentence(copies) for words in whose)
    assert not any(words in refusal_sentence(copies) for words in ("(shared)", "(arc 'beta')", "(the sessions"))
    assert warnings_of(copies) == (warning_sentence(copies),)
    assert warnings_of([]) == ()


@pytest.mark.skipif(sys.platform != "linux", reason="only there can a file name hold any byte")
def test_a_name_that_is_not_utf_8_is_looked_up_and_said_in_text_any_output_can_print(tmp_path):
    """Printed as it is, such a name would end `st-resume` in a UnicodeEncodeError."""
    root = a_tracking_root(tmp_path, committed=("context.md",))
    tracked, untracked = (os.fsdecode(name) for name in (b"context-caf\xe9.md", b"tasks-caf\xe9.md"))
    for name in (tracked, untracked):
        (root / name).write_text("x\n", encoding="utf-8")
    _git(root, "add", "--", tracked)

    copies = conflicted_copies(root, REGISTER)

    assert [copy.original for copy in copies] == [root / "tasks.md"]
    assert r"tasks-caf\udce9.md" in refusal_sentence(copies).encode("utf-8").decode("utf-8")


@pytest.mark.skipif(sys.platform != "linux", reason="only there can a file name hold any byte")
def test_an_original_and_an_arc_whose_names_are_not_utf_8_are_said_in_text_any_output_can_print(tmp_path):
    """Each name a sentence prints is escaped: the copy's, its original's, and the arc's."""
    entry, copy, arc = os.fsdecode(b"003-caf\xe9.md"), os.fsdecode(b"003-caf\xe9-PC.md"), os.fsdecode(b"g\xff")
    root = a_tracking_root(tmp_path, holding=(f"sessions/{entry}", f"sessions/{copy}", f"arcs/{arc}/context-PC.md"))

    said = warning_sentence(conflicted_copies(root, REGISTER))

    assert said.encode("utf-8").decode("utf-8") == said
    assert all(words in said for words in (
        r"003-caf\udce9-PC.md is a copy of", r"003-caf\udce9.md (the sessions outside any arc)", r"(arc 'g\udcff')"))
