"""`st-tracking init --external` — make or adopt an external tracking store (session-arcs step 3.1;
ARC-D9, ARC-D16, AB-D11, AB-D25).

`init --external F [--git-data G] [--fresh-history] [--repo-root P]`:

- an absent or empty F becomes a store: its own git repository whose git DATA lives at G (default
  `~/.local/share/session-tracking/<repo>.git`, `<repo>` the MAIN work tree's name), one commit
  holding `.gitignore` and the starter's four files (row 4.7; `tests/test_store_starter.py` has the
  rest of that story), then the clone's pointer (`git config --local sessiontracking.root`) — set LAST;
- a store whose git data is there is ADOPTED: no `git init`, the pointer only (and the first commit,
  when an earlier run stopped before it);
- a store whose git data is gone is refused in 3.2's sentence; `--fresh-history` starts a new
  history over its files;
- every refusal runs before the first change; a step that fails after it undoes nothing, says what
  exists, and the same command run again completes it.

Every test runs the real `st-tracking` launcher (`conftest.st_engine`) with PATH, HOME and cwd
pinned into `tmp_path` — the default git data lands there — against scratch projects, never a real
repository. Every refusal is asserted by its own words. The real home's
`~/.local/share/session-tracking` is WATCHED, never cleaned: a run that drifts there fails the test
naming the path. Self-contained on purpose — the mutation tool copies one test file plus conftest.py.
"""

import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="git not available")

PROJECT = "proj"
IGNORE = "!*.md\n!*.yaml\nlocal/\n*.st-tmp\n"
NEW_STORE = "chore(session-tracking): a new tracking store"
#: The starter files init seeds into a store it creates (row 4.7), in the order it names them.
STARTER = ["handoff/registry.yaml", "resume.yaml", "context.md", "tasks.md"]
#: What a new store's first commit holds.
SEEDED_TREE = sorted([".gitignore", *STARTER])
STARTS_WITH = "The store starts with handoff/registry.yaml, resume.yaml, context.md and tasks.md."
HOLDS_A_REGISTER = "The store holds a register, `{registry}`; init did not change it."
KEY = "sessiontracking.root"
UNSET_LINE = "git config --local --unset sessiontracking.root"

# The refusals' and warnings' own words.
NOT_A_STORE = "and is no tracking store"
A_FILE = "is a file, not a folder"
OWN_REPOSITORY = "the git data must live outside the tracking folder"
BAD_POINTER = "is a file but no `gitdir:` pointer"
INSIDE_PROJECT = "an external store lives outside the repository"
DATA_INSIDE_FOLDER = "would put the git data inside the tracking folder it versions"
DATA_INSIDE_PROJECT = "would put the git data inside a work tree of this repository"
DATA_TAKEN = "already exists and is not this folder's git data"
DATA_ELSEWHERE = "init never moves a store's git data"
DATA_REJECTED = "which git does not take as git data"
HISTORY_MISSING = "tracking history missing at"
FILES_INTACT = "The files in"
NOTHING_TO_REPLACE = "there is no lost history to replace"
UNBORN_WITH_FILES = "has no commit yet and holds files besides its .gitignore and init's own starter files"
POINTER_ELSEWHERE = "already names another folder, which exists"
POINTER_UNREADABLE = "this clone's pointer cannot be used"
IN_REPO = "this clone tracks in-repo"
REPOINTED = "named a folder that no longer exists"
ENV_OVERRIDES = "overrides the pointer"
UNDONE_NOTHING = "Nothing was undone"
POINTER_NOT_SET = "this clone's pointer was NOT set"
RUN_AGAIN = "Run the same command again"
RELATIVE = "a relative path"
LINKED_WORK_TREE = "is a linked work tree of the repository whose git data is at"
OWN_WORK_TREE = "names a work tree of its own (core.worktree = "
NOT_A_REPOSITORY = "not inside a git work tree"


def _fresh(n: int) -> str:
    return f"chore(session-tracking): a fresh history over {n} existing files"


# ---- the real home is watched, never cleaned (brief §4 case 16) --------------------------------------

_REAL_DATA = Path(os.path.expanduser("~")) / ".local" / "share" / "session-tracking"


def _listing(path: Path):
    return sorted(p.name for p in path.iterdir()) if path.is_dir() else None


@pytest.fixture(autouse=True)
def _the_real_home_is_untouched():
    before = (_REAL_DATA.exists(), _listing(_REAL_DATA))
    yield
    after = (_REAL_DATA.exists(), _listing(_REAL_DATA))
    assert after == before, f"a run wrote into the REAL {_REAL_DATA} — inspect it; nothing was removed"


# ---- the world ---------------------------------------------------------------------------------------

def _env(engine: Path, home: Path) -> dict:
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_") and k != "SESSION_TRACKING_ROOT"}
    env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", GIT_AUTHOR_NAME="t",
               GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t",
               HOME=str(home), LOCALAPPDATA=str(home / "AppData" / "Local"))
    env["PATH"] = f"{engine}{os.pathsep}{env['PATH']}"
    return env


def _without_an_identity(env: dict) -> dict:
    """git with no author identity and no fallback — a commit fails, every other step works."""
    bare = {k: v for k, v in env.items() if not k.startswith(("GIT_AUTHOR_", "GIT_COMMITTER_"))}
    bare.update(GIT_CONFIG_COUNT="1", GIT_CONFIG_KEY_0="user.useConfigOnly", GIT_CONFIG_VALUE_0="true")
    return bare


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))


class World:
    def __init__(self, tmp_path: Path, engine: Path):
        self.base = tmp_path
        self.home = tmp_path / "home"
        self.home.mkdir()
        self.env = _env(engine, self.home)
        self.project = self.new_project(tmp_path / "work" / PROJECT)
        self.folder = tmp_path / "OneDrive - Corp" / "agent-tracking" / PROJECT

    # -- git --
    def git(self, cwd: Path, *args: str, check: bool = True, env: dict = None) -> str:
        done = subprocess.run(["git", *args], cwd=cwd, env=env or self.env, capture_output=True, encoding="utf-8")
        if check and done.returncode != 0:
            raise AssertionError(f"git {' '.join(args)} failed: {done.stderr}")
        return done.stdout.strip()

    def new_project(self, path: Path) -> Path:
        path.mkdir(parents=True)
        self.git(path, "init", "-q", "-b", "main")
        _write(path / "code.txt", "0\n")
        self.git(path, "add", "code.txt")
        self.git(path, "commit", "-q", "-m", "init")
        return path

    def clone(self, path: Path) -> Path:
        self.git(self.base, "clone", "-q", str(self.project), str(path))
        return path

    def linked_worktree(self, path: Path) -> Path:
        self.git(self.project, "worktree", "add", "-q", str(path), "-b", "feature")
        return path

    def default_data(self, repo: str = PROJECT) -> Path:
        return self.home / ".local" / "share" / "session-tracking" / f"{repo}.git"

    # -- the command --
    def init(self, folder=None, *args: str, cwd: Path = None, env: dict = None):
        cwd = Path(cwd or self.project)
        assert cwd.resolve().is_relative_to(self.base.resolve()), cwd   # never a real repository
        argv = ["st-tracking", "init", "--external", str(folder or self.folder), *args]
        done = subprocess.run(argv, cwd=cwd, env=env or self.env, capture_output=True, encoding="utf-8")
        try:
            result = json.loads(done.stdout)
        except ValueError:
            raise AssertionError(f"not JSON (rc {done.returncode}): {done.stdout!r} {done.stderr!r}")
        return done.returncode, result

    # -- what is there --
    def pointer(self, project: Path = None):
        value = self.git(project or self.project, "config", "--local", "--get", KEY, check=False)
        return value or None

    def store(self, *args: str, folder: Path = None) -> str:
        return self.git(folder or self.folder, *args)

    def committed(self, folder: Path = None) -> list:
        return sorted(self.store("ls-tree", "-r", "--name-only", "HEAD", folder=folder).splitlines())

    def commits(self, folder: Path = None) -> int:
        return int(self.store("rev-list", "--count", "HEAD", folder=folder))

    def disk(self, root: Path) -> list:
        return sorted(p.relative_to(root).as_posix() for p in root.rglob("*")) if root.exists() else []

    def store_snapshot(self, folder: Path = None) -> dict:
        folder = folder or self.folder
        return {"log": self.store("log", "--format=%H %s", folder=folder),
                "status": self.store("status", "--porcelain", "--untracked-files=all", folder=folder),
                "pointer_file": (folder / ".git").read_bytes()}


@pytest.fixture
def world(tmp_path, st_engine) -> World:
    return World(tmp_path, st_engine)


def _a_store(world: World, **kw) -> dict:
    """A store made by the command itself (a test step, never a fixture: a fixture's failure is an
    ERROR the mutation tool cannot see)."""
    rc, result = world.init(**kw) if kw else world.init()
    assert (rc, result["status"]) == (0, "created"), result
    return result


def _lose_the_git_data(world: World, data: Path) -> Path:
    """The git data goes away — moved aside, never deleted."""
    aside = data.with_name("moved-aside.git")
    data.rename(aside)
    return aside


# ---- created -------------------------------------------------------------------------------------------

def test_an_absent_folder_becomes_a_store_whose_git_data_lives_outside_it(world):
    rc, result = world.init()

    assert (rc, result["status"]) == (0, "created"), result
    assert (result["root"], result["git_data"]) == (str(world.folder), str(world.default_data()))
    assert (result["pointer"], result["commits"], result["warnings"]) == ("set", 1, [])
    assert (world.folder / ".git").is_file()
    assert (world.folder / ".git").read_text(encoding="utf-8").strip() == f"gitdir: {world.default_data()}"
    assert (world.default_data() / "HEAD").is_file()
    assert world.committed() == SEEDED_TREE
    assert (world.folder / ".gitignore").read_text(encoding="utf-8") == IGNORE
    assert world.store("log", "--format=%s") == NEW_STORE
    assert world.store("symbolic-ref", "--short", "HEAD") == "main"
    assert world.store("status", "--porcelain", "--untracked-files=all") == ""
    assert world.git(world.folder, "config", "--get", "core.worktree", check=False) == ""
    assert world.pointer() == str(world.folder)
    assert world.git(world.project, "status", "--porcelain", "--untracked-files=all") == ""


def test_init_seeds_the_starter_files_as_the_package_holds_them_and_says_so(world):
    import sessiontracking
    shipped = Path(sessiontracking.__file__).parent / "assets" / "starter"

    rc, result = world.init()

    assert rc == 0, result
    assert world.disk(world.folder) == [".git", ".gitignore", "context.md", "handoff", "handoff/registry.yaml",
                                        "resume.yaml", "tasks.md"]
    assert {name: (world.folder / name).read_bytes() for name in STARTER} == \
        {name: (shipped / name).read_bytes() for name in STARTER}
    assert result["seeded"] == STARTER
    assert result["next"].startswith(STARTS_WITH), result["next"]


def test_an_empty_folder_becomes_a_store_the_same_way(world):
    world.folder.mkdir(parents=True)

    rc, result = world.init()

    assert (rc, result["status"], result["commits"]) == (0, "created", 1), result
    assert world.committed() == SEEDED_TREE
    assert world.pointer() == str(world.folder)


def test_from_a_linked_worktree_the_git_data_is_named_after_the_main_checkout(world):
    linked = world.linked_worktree(world.base / "work" / "proj-feature")

    rc, result = world.init(cwd=linked)

    assert (rc, result["status"]) == (0, "created"), result
    assert result["git_data"] == str(world.default_data(PROJECT))
    assert not world.default_data("proj-feature").exists()
    assert world.pointer(world.project) == world.pointer(linked) == str(world.folder)


def test_from_a_subfolder_the_project_is_the_work_trees_top(world):
    (world.project / "docs").mkdir()
    rc, result = world.init(cwd=world.project / "docs")
    assert (rc, result["status"]) == (0, "created"), result
    assert world.pointer() == str(world.folder)


def test_repo_root_names_the_project(world):
    other = world.new_project(world.base / "work" / "other")
    rc, result = world.init(None, "--repo-root", str(other))
    assert (rc, result["status"], result["git_data"]) == (0, "created", str(world.default_data("other"))), result
    assert (world.pointer(other), world.pointer(world.project)) == (str(world.folder), None)


# ---- adopted -------------------------------------------------------------------------------------------

def test_a_second_run_adopts_and_writes_nothing_in_the_store(world):
    _a_store(world)
    tree = world.store("rev-parse", "HEAD^{tree}")
    pointer_file, config = world.folder / ".git", world.default_data() / "config"
    stats = (os.stat(pointer_file).st_mtime_ns, os.stat(config).st_mtime_ns, os.stat(config).st_ino)

    rc, result = world.init()

    assert (rc, result["status"], result["pointer"], result["commits"]) == (0, "adopted", "unchanged", 1), result
    assert world.store("rev-parse", "HEAD^{tree}") == tree
    assert (os.stat(pointer_file).st_mtime_ns, os.stat(config).st_mtime_ns, os.stat(config).st_ino) == stats


def test_a_second_clone_adopts_the_folder_and_its_history_where_it_is(world):
    _a_store(world)
    copy = world.clone(world.base / "work" / "proj-copy")
    before = world.store_snapshot()

    rc, result = world.init(cwd=copy)

    assert (rc, result["status"], result["pointer"]) == (0, "adopted", "set"), result
    assert result["git_data"] == str(world.default_data())
    assert world.store_snapshot() == before
    assert not world.default_data("proj-copy").exists()
    assert world.pointer(copy) == str(world.folder)


def test_a_store_made_with_its_own_git_data_is_adopted_without_naming_it_again(world):
    elsewhere = world.base / "D drive" / "tracking.git"
    rc, result = world.init(None, "--git-data", str(elsewhere))
    assert (rc, result["status"], result["git_data"]) == (0, "created", str(elsewhere)), result

    rc, result = world.init()

    assert (rc, result["status"], result["git_data"]) == (0, "adopted", str(elsewhere)), result
    assert not world.default_data().exists()


def test_adopting_with_another_git_data_is_refused_and_the_data_stays(world):
    _a_store(world)
    other = world.base / "other-data" / "proj.git"
    before = world.store_snapshot()

    rc, result = world.init(None, "--git-data", str(other))

    assert (rc, result["status"]) == (1, "git_data_error"), result
    assert DATA_ELSEWHERE in result["reason"]
    assert str(world.default_data()) in result["reason"] and str(other) in result["reason"]
    assert world.store_snapshot() == before
    assert not other.exists() and not other.parent.exists()


# ---- the two-projects-one-name hazard -------------------------------------------------------------------

def test_two_projects_named_alike_never_share_one_git_data(world):
    first = world.new_project(world.base / "a" / "app")
    second = world.new_project(world.base / "b" / "app")
    first_folder = world.base / "tracking" / "a-app"
    second_folder = world.base / "tracking" / "b-app"
    rc, result = world.init(first_folder, cwd=first)
    assert (rc, result["status"]) == (0, "created"), result
    before = world.store_snapshot(first_folder)

    rc, result = world.init(second_folder, cwd=second)

    assert (rc, result["status"]) == (1, "git_data_error"), result
    assert DATA_TAKEN in result["reason"] and "--git-data" in result["reason"]
    assert str(world.default_data("app")) in result["reason"]
    assert world.store_snapshot(first_folder) == before
    assert not second_folder.exists()
    assert world.pointer(second) is None

    own = world.base / "data" / "b-app.git"
    rc, result = world.init(second_folder, "--git-data", str(own), cwd=second)       # the way out

    assert (rc, result["status"], result["git_data"]) == (0, "created", str(own)), result
    assert world.store_snapshot(first_folder) == before
    assert world.committed(second_folder) == SEEDED_TREE


# ---- the git data gone, and a fresh history -------------------------------------------------------------

def test_git_data_gone_is_refused_in_the_sentence_of_3_2_and_nothing_changes(world):
    _a_store(world)
    _lose_the_git_data(world, world.default_data())
    copy = world.clone(world.base / "work" / "proj-copy")
    pointer_file = (world.folder / ".git").read_bytes()
    files = world.disk(world.folder)

    rc, result = world.init(cwd=copy)

    assert (rc, result["status"]) == (1, "history_missing"), result
    assert f"{HISTORY_MISSING} {world.default_data()}" in result["reason"]
    assert f"{FILES_INTACT} {world.folder} are intact" in result["reason"]
    assert f'st-tracking init --external "{world.folder}" --fresh-history' in result["reason"]
    assert "restore" in result["reason"]
    assert (world.folder / ".git").read_bytes() == pointer_file
    assert world.disk(world.folder) == files
    assert not world.default_data().exists()
    assert world.pointer(copy) is None


def test_a_fresh_history_commits_every_file_of_the_folder_but_the_ignored_ones(world):
    _a_store(world)
    old_line = (world.folder / ".git").read_text(encoding="utf-8").strip()
    _lose_the_git_data(world, world.default_data())
    _write(world.folder / ".gitignore", "private/\nlocal/\n")                 # kept, and completed
    _write(world.folder / "context.md", "# Context\n")
    _write(world.folder / "arcs" / "x" / "arc.yaml", "key: ZZ\n")
    _write(world.folder / "handoff" / "registry.yaml", "version: 2\n")
    _write(world.folder / "local" / "handoff-runs" / "r" / "input.md", "run\n")
    _write(world.folder / "context.md.st-tmp", "half\n")
    _write(world.folder / "private" / "notes.md", "mine\n")

    rc, result = world.init(None, "--fresh-history")

    assert (rc, result["status"]) == (0, "fresh_history"), result
    assert (result["files"], result["replaced_pointer"], result["commits"]) == (6, old_line, 1)
    assert (result["git_data"], result["pointer"], result["seeded"]) == (str(world.default_data()), "unchanged", [])
    assert result["next"] == HOLDS_A_REGISTER.format(registry=world.folder / "handoff" / "registry.yaml")
    assert world.committed() == sorted([*SEEDED_TREE, "arcs/x/arc.yaml"])
    assert world.store("log", "--format=%s") == _fresh(6)
    assert (world.folder / ".gitignore").read_text(encoding="utf-8") == "private/\nlocal/\n*.st-tmp\n"
    assert world.store("status", "--porcelain", "--untracked-files=all") == ""
    assert (world.folder / "local" / "handoff-runs" / "r" / "input.md").is_file()


@pytest.mark.parametrize("gitignore, globally", [
    pytest.param("secret.md\nlocal/\n*.st-tmp\n", "", id="by-the-stores-gitignore"),
    pytest.param("\ufeffsecret.md", "", id="by-one-with-a-bom-and-no-last-newline"),
    pytest.param("local/\n*.st-tmp\n", "secret.md\n", id="by-a-global-ignore"),
])
def test_a_fresh_history_leaves_out_a_file_the_user_hides(world, gitignore, globally):
    """A .gitignore that is there is completed at its end and takes nothing back: what hid `secret.md` still does."""
    _a_store(world)
    _lose_the_git_data(world, world.default_data())
    _write(world.base / "global-ignore", globally)
    world.env.update(GIT_CONFIG_COUNT="1", GIT_CONFIG_KEY_0="core.excludesFile",
                     GIT_CONFIG_VALUE_0=str(world.base / "global-ignore"))
    _write(world.folder / ".gitignore", gitignore)
    _write(world.folder / "secret.md", "mine\n")

    rc, result = world.init(None, "--fresh-history")

    assert (rc, result["status"]) == (0, "fresh_history"), result
    assert world.committed() == SEEDED_TREE
    assert world.store("status", "--porcelain", "--untracked-files=all") == ""


def test_a_fresh_history_where_the_history_is_there_is_refused(world):
    _a_store(world)
    before = world.store_snapshot()

    rc, result = world.init(None, "--fresh-history")

    assert (rc, result["status"]) == (1, "folder_error"), result
    assert NOTHING_TO_REPLACE in result["reason"]
    assert world.store_snapshot() == before


def test_a_fresh_history_with_no_store_is_refused(world):
    rc, result = world.init(None, "--fresh-history")
    assert (rc, result["status"]) == (1, "folder_error"), result
    assert NOTHING_TO_REPLACE in result["reason"]
    assert not world.folder.exists() and not world.default_data().exists()
    assert world.pointer() is None


def test_a_fresh_history_never_takes_git_data_that_exists(world):
    _a_store(world)
    _lose_the_git_data(world, world.default_data())
    taken = world.base / "taken.git"
    taken.mkdir()
    pointer_file = (world.folder / ".git").read_bytes()

    rc, result = world.init(None, "--fresh-history", "--git-data", str(taken))

    assert (rc, result["status"]) == (1, "git_data_error"), result
    assert DATA_TAKEN in result["reason"]
    assert (world.folder / ".git").read_bytes() == pointer_file
    assert world.disk(taken) == []


# ---- refused folders ------------------------------------------------------------------------------------

def test_a_non_empty_folder_that_is_no_store_is_refused_and_left_alone(world):
    _write(world.folder / "notes.md", "mine\n")
    _write(world.folder / "sub" / "x.txt", "x\n")
    files = world.disk(world.folder)

    rc, result = world.init()

    assert (rc, result["status"]) == (1, "folder_error"), result
    assert f"holds 2 entries {NOT_A_STORE}" in result["reason"]
    assert "notes.md" in result["reason"] and "sub" in result["reason"]
    assert world.disk(world.folder) == files
    assert not world.default_data().exists()
    assert world.pointer() is None


def test_a_file_where_the_folder_should_be_is_refused(world):
    _write(world.folder, "not a folder\n")
    rc, result = world.init()
    assert (rc, result["status"]) == (1, "folder_error"), result
    assert A_FILE in result["reason"]
    assert world.folder.read_bytes() == b"not a folder\n"
    assert not world.default_data().exists()


def test_a_folder_holding_its_own_git_data_is_refused(world):
    world.folder.mkdir(parents=True)
    world.git(world.folder, "init", "-q")
    rc, result = world.init()
    assert (rc, result["status"]) == (1, "folder_error"), result
    assert OWN_REPOSITORY in result["reason"]
    assert (world.folder / ".git").is_dir() and not world.default_data().exists()


def test_a_dot_git_file_that_is_no_pointer_is_refused(world):
    _write(world.folder / ".git", "something else\n")
    rc, result = world.init()
    assert (rc, result["status"]) == (1, "folder_error"), result
    assert BAD_POINTER in result["reason"]
    assert (world.folder / ".git").read_bytes() == b"something else\n"


@pytest.mark.parametrize("where", ["inside", "itself"], ids=["inside", "itself"])
def test_a_folder_inside_the_project_is_refused_and_not_made(world, where):
    folder = world.project / "tracking" if where == "inside" else world.project
    rc, result = world.init(folder)
    assert (rc, result["status"]) == (1, "folder_error"), result
    assert INSIDE_PROJECT in result["reason"]
    assert not (world.project / "tracking").exists() and not world.default_data().exists()
    assert world.pointer() is None


def test_a_folder_inside_another_worktree_of_the_clone_is_refused(world):
    linked = world.linked_worktree(world.base / "work" / "proj-feature")
    rc, result = world.init(linked / "tracking")
    assert (rc, result["status"]) == (1, "folder_error"), result
    assert INSIDE_PROJECT in result["reason"]
    assert not (linked / "tracking").exists()


def _another_repositorys_linked_worktree(world: World, *, unborn: bool) -> Path:
    """A linked work tree of a repository that is not the project — on a branch with no commit yet
    when ``unborn`` (its files then stay staged, as `git checkout --orphan` leaves them)."""
    other = world.new_project(world.base / "elsewhere" / "other")
    tree = world.base / "elsewhere" / "other-wt"
    world.git(other, "worktree", "add", "-q", str(tree), "-b", "wt")
    if unborn:
        world.git(tree, "checkout", "-q", "--orphan", "fresh")
    return tree


def _a_checkout_whose_git_data_names_its_work_tree(world: World) -> Path:
    """A repository set up by hand the way a submodule is: git data outside, `core.worktree` set."""
    folder, data = world.base / "handmade" / "checkout", world.base / "handmade" / "data.git"
    folder.mkdir(parents=True)
    world.git(folder, "init", "-q", "-b", "main", f"--separate-git-dir={data}", str(folder))
    world.git(folder, "config", "core.worktree", str(folder))
    _write(folder / "notes.md", "mine\n")
    world.git(folder, "add", "notes.md")
    world.git(folder, "commit", "-q", "-m", "notes")
    return folder


def _untouched(world: World, tree: Path) -> dict:
    return {"log": world.git(tree, "log", "--format=%H %s", check=False),
            "status": world.git(tree, "status", "--porcelain", "--untracked-files=all"),
            "dot_git": (tree / ".git").read_bytes(),
            "branch": world.git(tree, "symbolic-ref", "-q", "HEAD", check=False)}


@pytest.mark.parametrize("unborn, flags", [(False, ()), (True, ()), (True, ("--fresh-history",))],
                         ids=["committed", "unborn", "unborn-fresh-history"])
def test_a_linked_worktree_of_another_repository_is_refused_and_left_alone(world, unborn, flags):
    tree = _another_repositorys_linked_worktree(world, unborn=unborn)
    before = _untouched(world, tree)

    rc, result = world.init(tree, *flags)

    assert (rc, result["status"]) == (1, "folder_error"), result
    assert f"{LINKED_WORK_TREE} {(world.base / 'elsewhere' / 'other' / '.git').resolve()}" in result["reason"]
    assert _untouched(world, tree) == before
    assert world.pointer() is None


def test_a_checkout_whose_git_data_names_its_own_work_tree_is_refused_and_left_alone(world):
    folder = _a_checkout_whose_git_data_names_its_work_tree(world)
    before = _untouched(world, folder)

    rc, result = world.init(folder)

    assert (rc, result["status"]) == (1, "folder_error"), result
    assert f"{OWN_WORK_TREE}{folder})" in result["reason"]
    assert "holds no path back to its folder" in result["reason"] and "submodule" in result["reason"]
    assert _untouched(world, folder) == before
    assert world.pointer() is None


def test_git_data_inside_the_folder_is_refused(world):
    rc, result = world.init(None, "--git-data", str(world.folder / "data.git"))
    assert (rc, result["status"]) == (1, "git_data_error"), result
    assert DATA_INSIDE_FOLDER in result["reason"]
    assert not world.folder.exists()


def test_git_data_inside_the_project_is_refused(world):
    rc, result = world.init(None, "--git-data", str(world.project / "data.git"))
    assert (rc, result["status"]) == (1, "git_data_error"), result
    assert DATA_INSIDE_PROJECT in result["reason"]
    assert not world.folder.exists() and not (world.project / "data.git").exists()


def test_a_pointer_file_naming_data_git_will_not_take_is_refused(world):
    junk = world.base / "junk.git"
    junk.mkdir()
    _write(world.folder / ".git", f"gitdir: {junk}\n")
    rc, result = world.init()
    assert (rc, result["status"]) == (1, "git_data_error"), result
    assert DATA_REJECTED in result["reason"] and str(junk) in result["reason"]
    assert world.disk(junk) == [] and world.pointer() is None


# ---- the clone's pointer --------------------------------------------------------------------------------

def test_a_pointer_naming_another_existing_folder_is_refused_before_anything_is_made(world):
    other = world.base / "other-store"
    other.mkdir()
    world.git(world.project, "config", "--local", KEY, str(other))

    rc, result = world.init()

    assert (rc, result["status"]) == (1, "pointer_error"), result
    assert POINTER_ELSEWHERE in result["reason"] and UNSET_LINE in result["reason"]
    assert str(other) in result["reason"] and str(world.folder) in result["reason"]
    assert not world.folder.exists() and not world.default_data().exists()
    assert world.pointer() == str(other)


def test_a_pointer_value_that_cannot_be_used_is_refused(world):
    world.git(world.project, "config", "--local", KEY, "relative/store")
    rc, result = world.init()
    assert (rc, result["status"]) == (1, "pointer_error"), result
    assert POINTER_UNREADABLE in result["reason"] and UNSET_LINE in result["reason"]
    assert not world.folder.exists()


def test_a_pointer_naming_a_folder_that_is_gone_is_repointed_with_a_warning(world):
    gone = world.base / "was-here"
    world.git(world.project, "config", "--local", KEY, str(gone))

    rc, result = world.init()

    assert (rc, result["status"], result["pointer"]) == (0, "created", "repointed"), result
    assert len(result["warnings"]) == 1
    assert REPOINTED in result["warnings"][0] and str(gone) in result["warnings"][0]
    assert world.pointer() == str(world.folder)


def test_the_moved_folder_is_adopted_at_its_new_place_with_its_history(world):
    _a_store(world)
    moved = world.base / "OneDrive - Corp" / "moved" / PROJECT
    moved.parent.mkdir()
    world.folder.rename(moved)
    log = world.store("log", "--format=%H %s", folder=moved)

    rc, result = world.init(moved)

    assert (rc, result["status"], result["pointer"]) == (0, "adopted", "repointed"), result
    assert str(world.folder) in result["warnings"][0]
    assert world.store("log", "--format=%H %s", folder=moved) == log
    assert world.store("status", "--porcelain", folder=moved) == ""
    assert world.pointer() == str(moved)


def test_from_a_subfolder_the_in_repo_register_at_the_top_is_found(world):
    _write(world.project / ".claude" / "handoff" / "registry.yaml", "version: 2\nroles: {}\n")
    (world.project / "docs").mkdir()
    rc, result = world.init(cwd=world.project / "docs")
    assert (rc, result["status"]) == (1, "pointer_error"), result
    assert result["reason"].startswith(IN_REPO), result   # 4.2-10: "another work tree of this clone tracks…" holds it too
    assert not world.folder.exists()


def test_a_project_that_tracks_in_repo_is_refused(world):
    _write(world.project / ".claude" / "handoff" / "registry.yaml", "version: 2\nroles: {}\n")
    rc, result = world.init()
    assert (rc, result["status"]) == (1, "pointer_error"), result
    assert result["reason"].startswith(IN_REPO), result   # 4.2-10, as above
    assert str(world.project / ".claude" / "handoff" / "registry.yaml") in result["reason"]
    assert not world.folder.exists() and world.pointer() is None


def test_session_tracking_root_in_the_environment_is_warned_about(world):
    env = {**world.env, "SESSION_TRACKING_ROOT": str(world.base / "from-env")}
    rc, result = world.init(env=env)
    assert (rc, result["status"]) == (0, "created"), result
    assert len(result["warnings"]) == 1
    assert ENV_OVERRIDES in result["warnings"][0] and str(world.base / "from-env") in result["warnings"][0]


# ---- usage and setup: exit 2 ----------------------------------------------------------------------------

@pytest.mark.parametrize("flag", ["--external", "--git-data"], ids=["external", "git-data"])
def test_a_relative_path_is_a_usage_error(world, flag):
    args = ["st-tracking", "init", "--external", "rel/store"] if flag == "--external" else \
        ["st-tracking", "init", "--external", str(world.folder), "--git-data", "rel/data.git"]
    done = subprocess.run(args, cwd=world.project, env=world.env, capture_output=True, encoding="utf-8")
    result = json.loads(done.stdout)
    assert (done.returncode, result["status"]) == (2, "error"), result
    assert RELATIVE in result["reason"] and flag in result["reason"]
    assert not (world.project / "rel").exists() and not world.folder.exists()


def test_outside_any_work_tree_is_a_usage_error(world):
    nowhere = world.base / "nowhere"
    nowhere.mkdir()
    rc, result = world.init(cwd=nowhere)
    assert (rc, result["status"]) == (2, "error"), result
    assert NOT_A_REPOSITORY in result["reason"]
    assert not world.folder.exists()


# ---- a step fails after the first change: nothing undone, a re-run completes ----------------------------

def test_a_commit_that_fails_leaves_the_pointer_unset_and_the_same_command_completes_it(world):
    rc, result = world.init(env=_without_an_identity(world.env))

    assert (rc, result["status"]) == (1, "failed"), result
    for words in (UNDONE_NOTHING, POINTER_NOT_SET, RUN_AGAIN, "no commit yet", str(world.default_data())):
        assert words in result["reason"], words
    assert world.pointer() is None
    assert (world.folder / ".git").is_file() and world.default_data().is_dir()

    rc, result = world.init()                                                     # the cause removed

    assert (rc, result["status"], result["pointer"], result["commits"]) == (0, "adopted", "set", 1), result
    assert (result["seeded"], world.committed()) == (STARTER, SEEDED_TREE)
    assert world.store("log", "--format=%s") == NEW_STORE
    assert world.store("status", "--porcelain", "--untracked-files=all") == ""
    assert world.pointer() == str(world.folder)


def test_a_fresh_history_that_fails_at_its_commit_is_completed_by_the_same_command(world):
    _a_store(world)
    _lose_the_git_data(world, world.default_data())
    _write(world.folder / "context.md", "# Context\n")
    copy = world.clone(world.base / "work" / "proj-copy")

    rc, result = world.init(None, "--fresh-history", cwd=copy, env=_without_an_identity(world.env))

    assert (rc, result["status"]) == (1, "failed"), result
    assert POINTER_NOT_SET in result["reason"] and RUN_AGAIN in result["reason"]
    assert world.pointer(copy) is None

    rc, result = world.init(cwd=copy)                                  # without the flag: refused

    assert (rc, result["status"]) == (1, "folder_error"), result
    assert UNBORN_WITH_FILES in result["reason"] and "--fresh-history" in result["reason"]
    assert world.pointer(copy) is None

    rc, result = world.init(None, "--fresh-history", cwd=copy)          # the same command

    assert (rc, result["status"], result["files"], result["commits"]) == (0, "fresh_history", 5, 1), result
    assert world.committed() == SEEDED_TREE
    assert world.store("log", "--format=%s") == _fresh(5)
    assert world.store("status", "--porcelain", "--untracked-files=all") == ""
    assert world.pointer(copy) == str(world.folder)


@pytest.mark.skipif(not hasattr(os, "geteuid") or os.geteuid() == 0, reason="needs POSIX permissions, not root")
def test_a_fresh_history_whose_git_init_fails_is_completed_by_the_same_command(world):
    """Measured (git 2.34.1): git writes the new pointer file BEFORE it fails to make the git data, so
    the folder reads as a store whose data is gone again — the same command then completes it."""
    _a_store(world)
    _lose_the_git_data(world, world.default_data())
    parent = world.default_data().parent
    parent.chmod(0o555)                                     # git init cannot make the new git data
    try:
        rc, result = world.init(None, "--fresh-history")
    finally:
        parent.chmod(0o755)

    assert (rc, result["status"]) == (1, "failed"), result
    assert UNDONE_NOTHING in result["reason"] and RUN_AGAIN in result["reason"]
    assert "is a tracking store whose git data is gone" in result["reason"]

    rc, result = world.init(None, "--fresh-history")

    assert (rc, result["status"], result["files"]) == (0, "fresh_history", 5), result
    assert world.committed() == SEEDED_TREE


def test_a_failure_that_leaves_no_pointer_file_says_how_to_put_the_old_one_back(tmp_path):
    """The window `--fresh-history` cannot close: the dead pointer file removed, and git failing before
    it writes the new one. Not reached on git 2.34 (see the test above), so pinned in-process."""
    from sessiontracking.store.init import FRESH_HISTORY, POINTER_SET, GitStepFailed, Plan, _what_exists_now
    from sessiontracking.store.layout import GitdirFile
    folder = tmp_path / "F"
    folder.mkdir()
    (folder / "context.md").write_bytes(b"# Context\n")
    dead = GitdirFile("gitdir: /gone/proj.git", Path("/gone/proj.git"))
    planned = Plan(FRESH_HISTORY, folder, tmp_path / "new.git", True, True, dead, POINTER_SET, None, ())

    reason = _what_exists_now(planned, GitStepFailed("`git init` failed: boom"))

    assert f"write the line `gitdir: /gone/proj.git` to {folder / '.git'}" in reason
    assert POINTER_NOT_SET in reason and RUN_AGAIN in reason


@pytest.mark.parametrize("change", ["line-changed", "target-back"], ids=["line-changed", "target-back"])
def test_the_dead_pointer_file_is_removed_only_while_it_is_still_the_one_planned(tmp_path, change):
    """The only delete in the package: re-checked right before the unlink, in-process."""
    from sessiontracking.store.init import FolderRefusal, _remove_the_dead_pointer
    from sessiontracking.store.layout import GitdirFile
    folder, gone = tmp_path / "F", tmp_path / "gone.git"
    planned = GitdirFile(f"gitdir: {gone}", gone)
    _write(folder / ".git", f"gitdir: {gone}\n")
    if change == "line-changed":
        _write(folder / ".git", f"gitdir: {tmp_path / 'other.git'}\n")
    else:
        gone.mkdir()
    before = (folder / ".git").read_bytes()

    with pytest.raises(FolderRefusal, match="changed while init ran"):
        _remove_the_dead_pointer(folder, planned)

    assert (folder / ".git").read_bytes() == before


def test_the_dead_pointer_file_is_removed_when_it_is_unchanged(tmp_path):
    from sessiontracking.store.init import _remove_the_dead_pointer
    from sessiontracking.store.layout import GitdirFile
    folder, gone = tmp_path / "F", tmp_path / "gone.git"
    _write(folder / ".git", f"gitdir: {gone}\n")
    _remove_the_dead_pointer(folder, GitdirFile(f"gitdir: {gone}", gone))
    assert not (folder / ".git").exists()


# ---- the exit table ---------------------------------------------------------------------------------------

EXIT_TABLE = {
    ("0", "created"), ("0", "adopted"), ("0", "fresh_history"),
    ("1", "folder_error"), ("1", "git_data_error"), ("1", "history_missing"), ("1", "pointer_error"),
    ("1", "failed"), ("1", "internal_tool_bug"), ("2", "error"),
}


def test_the_cli_documents_exactly_the_statuses_it_answers_with():
    from sessiontracking.store import cli
    rows = set(re.findall(r"^([012])\s+``([a-z_]+)``", cli.__doc__, flags=re.MULTILINE))
    assert rows == EXIT_TABLE
