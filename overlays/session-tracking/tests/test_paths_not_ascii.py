"""A part of a path that holds a letter outside ASCII (T-194, AB-D31 (5); the multi-path extra probe's X2).

git's letter-case magic (`:(top,icase,literal)`, which the adapter hands every pathspec on a disk that ignores letter
case) folds ASCII letters only: a held `é.md` handed as `É.md` — ONE file on such a disk — was silently missed, on
git 2.34 and Git for Windows 2.55 alike (`reports/T-194-multipath-extra-probe.txt`, the lines X2). So, on such a disk,
a part that holds a letter outside ASCII is spelled as the DISK lists it (`gitio.outside_ascii_as_the_disk_lists`,
through `gitio.name_on_disk`: its folder listed once, the entry found by identity) BEFORE the magic is applied. A
part that is pure ASCII is not looked up — its folder is not listed; a part that is not on disk stays as given; a
disk that tells letter case apart looks nothing up. Not for a read on a ref (`spellings_on_a_ref` asks the index's
spelling, which folds any letter). Left as it is (AB-D31): a name whose INDEX and DISK spellings differ in the case of
such a letter.

| what | where | the verdict |
|---|---|---|
| a held name outside ASCII handed in another case — a FILE part (and a new file's name), a FOLDER part, a folded character that is no `isalpha()` letter — each in ONE call naming a second path | a case-insensitive disk | what `git status`, `git diff --cached` and HEAD say after the clean check, the stage, both undos and the commit |
| the COST: which folders are listed | a case-insensitive disk | the listings counted (a spy on `os.listdir`) |
| a part that is not on disk — a file gone, and a name `lower()` equates with another that the disk tells apart | a case-insensitive disk | git's clean check: the given name reaches nothing |
| the CONTROL: a disk that tells letter case apart | pytest's own folder | nothing listed, the two names two files |

**Letter case needs a case-INSENSITIVE filesystem** — the folders `$ST_TEST_CASE_INSENSITIVE_DIRS` names, else pytest's
own folder, then `/mnt/i/workspaces/tmp`; each such test builds in a folder of its own and REMOVES that one folder
when it ends (T-193); with none, it SKIPS, naming what is missing. Case ids differ by more than letter case.

**Executable-spec style, triaged per test:** a story that varies a sequence (stage, undo, stage, commit) reads
`given_ / when_ / then_`; the not-on-disk cases are a state -> verdict family (builder nouns, one verdict); the
listing counts are structural one-offs and say so. Self-contained — the mutation tool copies one test file plus
conftest.py — every world is built in the test body, and a helper FAILS, it never ERRORS. Only the adapter's PUBLIC
methods are called, so the engine before this change is red for its behaviour, never for a missing name.
"""

import os
import shutil
import subprocess
import tempfile
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Iterator, List, Tuple

import pytest

from sessiontracking.arcs.gitops import ArcGit

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="git not available")

# ---- the words of the world ---------------------------------------------------------------------------------------

MAIN, CLAUDE = "main", ".claude"
E_ACUTE, E_ACUTE_UPPER = "é", "É"      # é, É — one letter outside ASCII, in its two cases
CAFE, CAFE_UPPER = f"caf{E_ACUTE}", f"CAF{E_ACUTE_UPPER}"
N_TILDE, N_TILDE_UPPER = "\u00f1", "\u00d1"     # ñ, Ñ — the name of a NEW file
CIRCLED_A, CIRCLED_A_UPPER = "\u24d0", "\u24b6"  # ⓐ, Ⓐ — the disk folds them; `isalpha()` says no letter
KELVIN = "K"                                  # the Kelvin sign: `lower()` makes it `k`; the disk keeps it apart
CANDIDATES_VAR = "ST_TEST_CASE_INSENSITIVE_DIRS"
DRVFS_SCRATCH = Path("/mnt/i/workspaces/tmp")
CASE_PREFIX = "st-t194-ascii."
ONE, TWO = "one\n", "two\n"


@dataclass(frozen=True)
class Held:
    """A world of the X2 kind: ``tracked`` (path from the top -> text) committed and then CHANGED; ``new`` files
    written beside them; ``given`` — the paths ONE call is handed, in another letter case where the name allows —
    and what git must say: ``staged`` (`git diff --cached --name-status`, sorted) and ``left`` after both undos."""
    tracked: Tuple[str, ...]
    new: Tuple[str, ...]
    given: Tuple[str, ...]
    staged: Tuple[str, ...]
    left: Tuple[str, ...]


#: The FILE part (X2 as measured: `.claude/é.md` handed as `.claude/É.md`, beside `.claude/context.md`, and a NEW
#: `ñ.md` handed as `Ñ.md`), the FOLDER part (`arcs/café` handed as `arcs/CAFÉ`, a tracked file and a NEW one inside),
#: and a character the disk folds that is no `isalpha()` letter (`ⓐ.md` handed as `Ⓐ.md`; measured one file on drvfs).
HELD = {
    "a-file-part": Held(tracked=(f"{CLAUDE}/context.md", f"{CLAUDE}/{E_ACUTE}.md"), new=(f"{CLAUDE}/{N_TILDE}.md",),
                        given=(f"{CLAUDE}/context.md", f"{CLAUDE}/{E_ACUTE_UPPER}.md", f"{CLAUDE}/{N_TILDE_UPPER}.md"),
                        staged=(f"A {CLAUDE}/{N_TILDE}.md", f"M {CLAUDE}/context.md", f"M {CLAUDE}/{E_ACUTE}.md"),
                        left=(f"?? {CLAUDE}/{N_TILDE}.md",)),
    "a-folder-part": Held(tracked=(f"arcs/{CAFE}/context.md",), new=(f"arcs/{CAFE}/new.md",),
                          given=(f"arcs/{CAFE_UPPER}/context.md", f"arcs/{CAFE_UPPER}/new.md"),
                          staged=(f"A arcs/{CAFE}/new.md", f"M arcs/{CAFE}/context.md"),
                          left=(f"?? arcs/{CAFE}/new.md",)),
    "a-circled-letter": Held(tracked=(f"{CLAUDE}/context.md", f"{CLAUDE}/{CIRCLED_A}.md"), new=(),
                             given=(f"{CLAUDE}/context.md", f"{CLAUDE}/{CIRCLED_A_UPPER}.md"),
                             staged=(f"M {CLAUDE}/context.md", f"M {CLAUDE}/{CIRCLED_A}.md"), left=()),
}


# ---- a case-insensitive folder, found at run time (as tests/test_paths_git_is_handed.py) ----------------------------

def case_candidates(tmp_path: Path) -> list:
    named = os.environ.get(CANDIDATES_VAR)
    if named is not None:
        return [Path(folder) for folder in named.split(os.pathsep) if folder]
    return [tmp_path, DRVFS_SCRATCH]


def _same_entry(a: Path, b: Path) -> bool:
    try:
        return os.path.samestat(os.lstat(a), os.lstat(b))
    except OSError:
        return False


def a_case_insensitive_folder(tmp_path: Path) -> Path:
    """The first candidate where a name in another letter case — ASCII and not — is the same folder, or a SKIP."""
    for candidate in case_candidates(tmp_path):
        if not candidate.is_dir():
            continue
        with tempfile.TemporaryDirectory(prefix=CASE_PREFIX + E_ACUTE, dir=candidate) as throwaway:
            if _same_entry(Path(throwaway), Path(throwaway).parent / Path(throwaway).name.upper()):
                return candidate
    pytest.skip(f"no case-insensitive filesystem among {[str(c) for c in case_candidates(tmp_path)]} "
                f"(set {CANDIDATES_VAR} to a folder on one)")


@contextmanager
def a_case_insensitive_base(tmp_path: Path) -> Iterator[Path]:
    """A fresh folder on a case-insensitive filesystem, removed with the worlds in it when the body ends (T-193)."""
    with tempfile.TemporaryDirectory(prefix=CASE_PREFIX, dir=a_case_insensitive_folder(tmp_path)) as base:
        yield Path(base)


def a_folder_that_tells_letter_case_apart(tmp_path: Path) -> Path:
    """pytest's own folder, where `é` and `É` are two names — or a SKIP where they are one (the control's premise)."""
    (tmp_path / E_ACUTE).mkdir()
    if _same_entry(tmp_path / E_ACUTE, tmp_path / E_ACUTE_UPPER):
        pytest.skip(f"{tmp_path} ignores letter case: the control needs a filesystem that tells it apart")
    return tmp_path / "control"


@pytest.fixture(autouse=True)
def _git_with_no_user_configuration(monkeypatch):
    """The adapter runs IN this process: git gets an identity and no user configuration."""
    for name, value in _GIT_SETTINGS.items():
        monkeypatch.setenv(name, value)


# ---- git, and the world: wiring every noun below hides ---------------------------------------------------------------

_GIT_SETTINGS = {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1", "GIT_AUTHOR_NAME": "t",
                 "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}


def _git(top: Path, *args: str) -> str:
    """``git <args>`` in ``top``, which must succeed, its names unquoted (`core.quotePath=false`): its stdout lines."""
    env = {**{k: v for k, v in os.environ.items() if not k.startswith("GIT_")}, **_GIT_SETTINGS}
    done = subprocess.run(["git", "-c", "core.quotePath=false", *args], cwd=top, env=env, capture_output=True,
                          encoding="utf-8")
    assert done.returncode == 0, f"git {' '.join(args)} failed in {top}: {done.stderr}"
    return done.stdout.rstrip("\n")


def _lines(text: str) -> List[str]:
    return sorted(line.replace("\t", " ") for line in text.split("\n") if line)


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))


def a_repository(top: Path, files: Dict[str, str]) -> Path:
    """A repository at ``top`` on `main` with ``files`` (path from the top -> text) committed."""
    top.mkdir(parents=True)
    _git(top, "init", "-q", "-b", MAIN)
    for rel, text in files.items():
        _write(top / rel, text)
    _git(top, "add", *files)
    _git(top, "commit", "-q", "-m", "init")
    return top


def staged(top: Path) -> List[str]:
    """What the index holds that HEAD does not, as `git diff --cached --name-status` says it, sorted."""
    return _lines(_git(top, "diff", "--cached", "--name-status"))


def status(top: Path) -> List[str]:
    return _lines(_git(top, "status", "--porcelain", "--untracked-files=all"))


def head_files(top: Path) -> List[str]:
    """The files HEAD's commit changed, as `git show --name-status` names them, sorted."""
    return _lines(_git(top, "show", "--name-status", "--format=", "HEAD"))


# ---- a held name outside ASCII, handed in another case: a story ------------------------------------------------------

def given_a_repository_holding(world: Held, base: Path) -> Path:
    """``world``'s tracked files committed, then each CHANGED, and its new files written beside them."""
    top = a_repository(base / "held", {rel: ONE for rel in world.tracked})
    for rel in (*world.tracked, *world.new):
        _write(top / rel, TWO)
    return top


def when_one_call_stages_it_and_both_undos_run(top: Path, world: Held) -> Tuple[bool, List[str], List[str], List[str]]:
    """ONE clean check of every given path, ONE `add` of them, then the undos a rollback uses — `unstage_new` of the
    new files, `restore_head` of the tracked ones. What the clean check answered, what was staged, and what is staged
    and left after the undos."""
    adapter, given = ArcGit(top), [top / rel for rel in world.given]
    clean = adapter.is_clean(given)
    adapter.stage(given)
    held = staged(top)
    new = [top / rel for rel in world.given if _is_new(rel, world)]
    if new:   # `git rm` with no pathspec is an error: a world with no new file has nothing to unstage
        adapter.unstage_new(new)
    adapter.restore_head([top / rel for rel in world.given if not _is_new(rel, world)])
    return clean, held, staged(top), status(top)


def _is_new(given: str, world: Held) -> bool:
    """Whether the path ``given`` (in any letter case) names one of ``world``'s new files."""
    return given.lower() in {rel.lower() for rel in world.new}


def when_it_is_changed_again_and_one_call_commits_it(top: Path, world: Held) -> Tuple[List[str], List[str]]:
    """The tracked files changed again, then ONE `add` and ONE commit of every given path: HEAD's files and what is
    left."""
    for rel in world.tracked:
        _write(top / rel, TWO)
    adapter, given = ArcGit(top), [top / rel for rel in world.given]
    adapter.stage(given)
    adapter.commit_paths("the changes", given)
    return head_files(top), status(top)


def then_git_saw_staged_undid_and_committed_it(world: Held, undone: tuple, committed: tuple) -> None:
    """THE verdict of the story: the clean check was not clean, `add` staged every file under the spelling git
    holds, both undos left nothing staged (and the new files untracked), and the commit holds the same files with
    nothing left."""
    assert undone == (False, list(world.staged), [], list(world.left)), undone
    assert committed == (list(world.staged), []), committed


# ---- which folders are listed: a spy -----------------------------------------------------------------------------------

def listing_spy(monkeypatch, top: Path) -> List[Path]:
    """Every folder at or below ``top`` that `os.listdir` lists from now on, appended in order to the list returned."""
    listed: List[Path] = []
    real = os.listdir

    def spy(path="."):
        if Path(path).is_absolute() and (Path(path) == top or top in Path(path).parents):
            listed.append(Path(path))
        return real(path)

    monkeypatch.setattr(os, "listdir", spy)
    return listed


# ---- a part that is not on disk ----------------------------------------------------------------------------------------

#: Per case: what is committed (path -> text), what then happens on disk, the path the caller hands (not on disk), and
#: the file git must see dirty for the premise.
NOT_ON_DISK = {
    # `é.md` committed and moved away: the given `É.md` has no entry to take a spelling from — the accepted limit
    "gone-from-disk": ({f"{CLAUDE}/{E_ACUTE}.md": ONE}, "moved", f"{CLAUDE}/{E_ACUTE_UPPER}.md",
                       f" D {CLAUDE}/{E_ACUTE}.md"),
    # `k.md` committed and changed; the given name is the Kelvin sign's: `lower()` equates the two, the disk does not
    "kelvin-sign": ({f"{CLAUDE}/k.md": ONE}, "changed", f"{CLAUDE}/{KELVIN}.md", f" M {CLAUDE}/k.md"),
}


def a_repository_whose_file_is(case: str, base: Path) -> Path:
    """The world of ``case`` (`NOT_ON_DISK`): its file committed, then moved out of the repository or changed."""
    files, what, _, _ = NOT_ON_DISK[case]
    top = a_repository(base / "not-on-disk", files)
    (rel,) = files
    if what == "moved":
        os.rename(top / rel, base / "moved-away.md")
    else:
        _write(top / rel, TWO)
    return top


def then_the_given_name_reaches_nothing(case: str, top: Path) -> None:
    """The file is dirty (git says so), and handed the given name — which is not on disk — the clean check finds
    nothing: the name stayed as given."""
    _, _, given, dirty = NOT_ON_DISK[case]
    assert (_git(top, "status", "--porcelain").split("\n"), ArcGit(top).is_clean([top / given])) == ([dirty], True)


# ---- the tests ---------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("case", list(HELD))
def test_a_held_name_outside_ascii_handed_in_another_case_is_seen_staged_undone_and_committed(tmp_path, case):
    """On a disk that ignores letter case, a held name outside ASCII handed in another letter case — `.claude/é.md`
    given as `.claude/É.md` beside `.claude/context.md`, with a NEW `ñ.md` given as `Ñ.md`; the folder `arcs/café`
    given as `arcs/CAFÉ`, a tracked file and a new one inside; `ⓐ.md` given as `Ⓐ.md`, a character the disk folds
    that `isalpha()` calls no letter — is seen dirty by ONE clean check, staged by ONE add under the spelling git holds, undone
    by both undos a rollback uses, and — changed again — committed whole by ONE commit. git's letter-case magic
    folds ASCII letters only, so such a part is spelled as the disk lists it first (AB-D31 (5)). Red on the engine
    before this change: handed `É.md`, git was silent (the clean check said clean) and `add` stopped with `pathspec
    did not match` (exit 128) — measured at the checkpoint, X2."""
    with a_case_insensitive_base(tmp_path) as base:
        top = given_a_repository_holding(HELD[case], base)
        undone = when_one_call_stages_it_and_both_undos_run(top, HELD[case])
        committed = when_it_is_changed_again_and_one_call_commits_it(top, HELD[case])
        then_git_saw_staged_undid_and_committed_it(HELD[case], undone, committed)


def test_a_pure_ascii_path_lists_no_folder_and_a_part_outside_ascii_lists_its_own_once(tmp_path, monkeypatch):
    """A structural one-off, imperative on purpose (a count has no story).

    On a disk that ignores letter case a pure-ASCII path handed in another case (`.CLAUDE/context.md`) is matched by
    git's letter-case magic alone, so no folder is listed for it; a part holding a letter outside ASCII (`É.md`)
    lists ITS folder, `.claude`, exactly once. Red on a drift that looks every part up (ASCII too), and on one that
    looks none up (the `É.md` change is then missed); red on the engine before this change: handed `.CLAUDE` plain,
    git called the change clean (only its "no folder listed" holds there — the second review's E5)."""
    with a_case_insensitive_base(tmp_path) as base:
        top = given_a_repository_holding(HELD["a-file-part"], base)
        listed = listing_spy(monkeypatch, top)
        ascii_clean = ArcGit(top).is_clean([top / ".CLAUDE" / "context.md"])
        asked = list(listed)
        outside_clean = ArcGit(top).is_clean([top / CLAUDE / f"{E_ACUTE_UPPER}.md"])
        assert (ascii_clean, asked, outside_clean, listed) == (False, [], False, [top / CLAUDE]), listed


@pytest.mark.parametrize("case", list(NOT_ON_DISK))
def test_a_part_that_is_not_on_disk_stays_as_given(tmp_path, case):
    """A part holding a letter outside ASCII that is NOT on disk has no entry to take a spelling from, so it stays
    as given: `É.md` for a file `é.md` moved away is not matched (the accepted limit), and the Kelvin sign's `K.md`,
    which `lower()` equates with a tracked `k.md` but the disk keeps apart (measured on this drive: `lstat` of the
    one is not the other), is NOT taken for `k.md` — the identity check (`gitio.name_on_disk`) decides, never the
    letters. Green on the engine before this change (it handed the name as given): a characterization of what is
    left, and the control of the identity check — red on a drift that takes a listed name by its letters alone
    (`kelvin-sign`)."""
    with a_case_insensitive_base(tmp_path) as base:
        top = a_repository_whose_file_is(case, base)
        then_the_given_name_reaches_nothing(case, top)


def test_on_a_disk_that_tells_letter_case_apart_nothing_is_looked_up(tmp_path, monkeypatch):
    """A structural one-off, imperative on purpose — THE CONTROL of this file.

    On a disk that tells letter case apart `.claude/é.md` and `.claude/É.md` are two files: with `é.md` committed and
    changed, a clean check handed `É.md` — which nothing holds — says clean, and NO folder is listed: the path is
    handed to git as given. Green on the engine before this change: nothing may move here. Red on a drift that looks
    parts up on every disk."""
    top = given_a_repository_holding(HELD["a-file-part"], a_folder_that_tells_letter_case_apart(tmp_path))
    listed = listing_spy(monkeypatch, top)
    clean = ArcGit(top).is_clean([top / CLAUDE / f"{E_ACUTE_UPPER}.md"])
    assert (clean, listed) == (True, []), listed
