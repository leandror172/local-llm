"""Is the tracking root a store a command may use? — `store/usable.py` (session-arcs step 3.4; ARC-D9,
ARC-D16, AB-D25).

`unusable_store_reason(folder, source=)` is PURE: the folder's kind (`layout.classify_folder`) decides
the sentence. `check_usable_store(roots)` asks it under an EXTERNAL root only, then asks the store's git
whether its HEAD is on a branch. Every refusal is asserted by its own words.

**Executable-spec style, pure-function form** (`docs/patterns/test-authoring-executable-spec.md` § 5):
nothing here consumes a sequence, so there is no `when_` — builder nouns (`a_folder_that_is`,
`a_usable_store`, …) and verdict verbs (`accepts`, `refuses`, `check_accepts`, `check_refuses`).
Real git on scratch folders; never a real repository. Self-contained on purpose — the mutation tool
copies one test file plus conftest.py.
"""

import shutil
import subprocess
from pathlib import Path

import pytest

from sessiontracking.roots import FROM_ENV, FROM_GIT_CONFIG, RootError, Roots
from sessiontracking.store.layout import Folder, FolderKind, GitdirFile, history_missing_message
from sessiontracking.store.usable import StoreUnusable, check_usable_store, unusable_store_reason

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="git not available")

# The refusals' own words.
STALE_POINTER = "so the pointer is stale"
MOVED_FOLDER = "If the folder moved, `st-tracking init --external <new path>` adopts it at its new place"
NOT_A_STORE = "it is not a tracking store"
HOW_TO_MAKE_ONE = "st-tracking init --external"
DETACHED_STORE = "has no branch checked out (a detached HEAD)"
LOST_COMMIT = "a commit there would be on no branch, and lost"
DATA_NOT_TAKEN = "git does not take its git data"

FOLDER = Path("/sync/OneDrive - Corp/agent-tracking/proj")
DATA = Path("/home/u/.local/share/session-tracking/proj.git")
POINTER = GitdirFile(line=f"gitdir: {DATA}", target=DATA)
#: Every kind that is no store at all — the one refusal "not a tracking store" covers them.
NO_STORE_KINDS = (FolderKind.EMPTY, FolderKind.NOT_A_FOLDER, FolderKind.REPOSITORY,
                  FolderKind.UNREADABLE_POINTER, FolderKind.FOREIGN)
#: The two settings that can name a tracking root — a stale-pointer refusal names the one that did.
SOURCES = (FROM_ENV, FROM_GIT_CONFIG)


# ---- builders: folders as `classify_folder` reports them --------------------------------------------

def a_folder_that_is(kind: FolderKind) -> Folder:
    """``FOLDER`` of ``kind``; the two store kinds carry their pointer, as `classify_folder` gives it."""
    pointer = POINTER if kind in (FolderKind.STORE, FolderKind.STORE_DATA_GONE) else None
    return Folder(FOLDER, kind, pointer=pointer)


# ---- verdicts on the sentence ---------------------------------------------------------------------------

def accepts(folder: Folder) -> None:
    assert unusable_store_reason(folder, source=FROM_ENV) is None


def refuses(folder: Folder, *, source: str, saying: tuple, not_saying: tuple = ()) -> str:
    """The refusal names the folder and every word in ``saying``, none in ``not_saying``."""
    reason = unusable_store_reason(folder, source=source)
    assert reason is not None and str(FOLDER) in reason, reason
    assert all(word in reason for word in saying), reason
    assert not any(word in reason for word in not_saying), reason
    return reason


# ---- the sentence, from the folder's kind (pure) ---------------------------------------------------

def test_a_store_whose_git_data_is_there_has_no_reason_to_refuse():
    accepts(a_folder_that_is(FolderKind.STORE))


@pytest.mark.parametrize("source", SOURCES)
def test_a_folder_that_is_not_there_is_a_stale_pointer_named_by_its_source(source):
    refuses(a_folder_that_is(FolderKind.ABSENT), source=source, saying=(source, STALE_POINTER, MOVED_FOLDER))


def test_git_data_gone_is_step_3_2s_sentence_word_for_word():
    assert unusable_store_reason(a_folder_that_is(FolderKind.STORE_DATA_GONE), source=FROM_GIT_CONFIG) == \
        history_missing_message(FOLDER, DATA)


@pytest.mark.parametrize("kind", NO_STORE_KINDS, ids=[kind.name for kind in NO_STORE_KINDS])
def test_every_other_kind_is_not_a_tracking_store_and_says_how_one_is_made(kind):
    refuses(a_folder_that_is(kind), source=FROM_GIT_CONFIG,
            saying=(FROM_GIT_CONFIG, kind.value, NOT_A_STORE, HOW_TO_MAKE_ONE), not_saying=(STALE_POINTER,))


# ---- builders: real folders, real git ---------------------------------------------------------------

def _git(cwd: Path, *args: str) -> str:
    done = subprocess.run(["git", *args], cwd=cwd, capture_output=True, encoding="utf-8")
    assert done.returncode == 0, f"git {' '.join(args)}: {done.stderr}"
    return done.stdout.strip()


def a_project(tmp_path: Path) -> Path:
    project = tmp_path / "work" / "proj"
    project.mkdir(parents=True)
    _git(project, "init", "-q", "-b", "main")
    return project


def a_usable_store(tmp_path: Path) -> Path:
    """A store as `st-tracking init --external` makes one: git data outside the folder, one commit."""
    folder = tmp_path / "OneDrive - Corp" / "agent-tracking" / "proj"
    data = tmp_path / "local" / "proj.git"
    folder.mkdir(parents=True)
    data.parent.mkdir(parents=True)
    _git(folder, "init", "-q", "-b", "main", f"--separate-git-dir={data}")
    (folder / ".gitignore").write_text("local/\n", encoding="utf-8")
    _git(folder, "add", ".gitignore")
    _git(folder, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "a store")
    return folder


def a_store_on_a_detached_head(tmp_path: Path) -> Path:
    store = a_usable_store(tmp_path)
    _git(store, "checkout", "-q", "--detach")
    return store


def a_store_whose_git_data_git_will_not_take(tmp_path: Path) -> Path:
    """`classify_folder` calls a pointer whose target EXISTS a store; an empty folder there is no git data."""
    store = a_usable_store(tmp_path)
    empty = tmp_path / "empty.git"
    empty.mkdir()
    (store / ".git").write_text(f"gitdir: {empty}\n", encoding="utf-8")
    return store


def roots_of(tmp_path: Path, tracking: Path) -> Roots:
    """The scratch project's roots, the tracking root named by git config."""
    return Roots(a_project(tmp_path), tracking, FROM_GIT_CONFIG)


# ---- verdicts on the check ----------------------------------------------------------------------------

def check_accepts(roots: Roots) -> None:
    check_usable_store(roots)


def check_refuses(roots: Roots, *, saying: tuple) -> None:
    """A `StoreUnusable` — which is a `RootError`, so every command reporting one reports it — naming
    the tracking root and every word in ``saying``."""
    with pytest.raises(StoreUnusable) as caught:
        check_usable_store(roots)
    assert isinstance(caught.value, RootError)
    assert str(roots.tracking) in str(caught.value)
    assert all(word in str(caught.value) for word in saying), str(caught.value)


# ---- the check, on real folders ---------------------------------------------------------------------

def test_a_usable_external_store_passes(tmp_path):
    check_accepts(roots_of(tmp_path, a_usable_store(tmp_path)))


def test_an_in_repo_root_is_never_asked_even_when_its_folder_is_missing(tmp_path):
    """The control: the same absent folder refuses nothing inside the project, and is refused outside it."""
    roots = roots_of(tmp_path, tmp_path / "work" / "proj" / ".tracking")
    check_accepts(roots)
    check_refuses(Roots(roots.project, tmp_path / "gone", FROM_GIT_CONFIG), saying=(STALE_POINTER,))


def test_a_store_on_a_detached_head_is_refused(tmp_path):
    check_refuses(roots_of(tmp_path, a_store_on_a_detached_head(tmp_path)), saying=(DETACHED_STORE, LOST_COMMIT))


def test_git_data_git_will_not_take_is_said_in_words_not_a_traceback(tmp_path):
    check_refuses(roots_of(tmp_path, a_store_whose_git_data_git_will_not_take(tmp_path)), saying=(DATA_NOT_TAKEN,))
