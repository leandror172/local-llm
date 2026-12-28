"""`st-tracking install` and the repository it is run in (session-arcs steps 4.1, 4.6; the mends after review 4.1-2,
part 1): what git is asked and what the install says of the repository (R3), how it writes (a kill leaves the old
state or the whole file), and what it refuses before the first write.

**Written in the executable-spec style (`docs/patterns/test-authoring-executable-spec.md`), triaged per test:**

- the refusals — a state → verdict family: builder nouns (`git_that_cannot_be_started`, …), ONE verdict
  (`then_refused_and_the_world_as_it_was`), parametrized; each with a control that must NOT be refused;
- a write cut off — a state → verdict family: the file the process dies at → the rerun completes it
  (`then_cut_off_and_completed_by_the_same_command`);
- `next` — stories that vary a SEQUENCE of commands: `given_ / when_ / then_`; the command `next` prints is RUN;
- the warnings and `project` — a state → verdict family over the answer's fields;
- the question on a terminal — a story with a pseudo-terminal.

Every world has its own home folder and `CODEX_HOME` under `tmp_path`; `PATH` holds stubs for `claude` and `codex`
only where a test is about them. The process's own home is WATCHED, never cleaned: a stat of each folder this command
writes into there. Every world is built in the test's body; a helper FAILS, it never ERRORS. Self-contained on
purpose: the mutation tool copies one test file plus conftest.py.
"""

import json
import os
import pty
import re
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

import sessiontracking

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="git not available")

# ---- the vocabulary: constants ----------------------------------------------------------------------------------

SRC = Path(sessiontracking.__file__).resolve().parent.parent
ASSETS = SRC / "sessiontracking" / "assets"
RULES_TEXT = (ASSETS / "rules" / "session-rules.md").read_bytes().decode("utf-8")
BLOCK = f"<!-- overlay:session-tracking v12 -->\n{RULES_TEXT.rstrip()}\n<!-- /overlay:session-tracking -->"
BOTH = "claude-code,codex"
SKILLS = ("session-handoff", "session-resume")
STARTER = [".gitignore", "context.md", "handoff/registry.yaml", "resume.yaml", "tasks.md"]
IGNORE = b"!*.md\n!*.yaml\nlocal/\n*.st-tmp\n"
#: How long a command may take before the test calls it hung.
PATIENCE = 60

# ---- the process's own home is watched, never cleaned -----------------------------------------------------------

_HOME = Path(os.path.expanduser("~"))
#: The folders the command writes into below a home folder (not `~/.claude` itself: Claude Code writes there), and
#: the one file it writes directly in `~/.claude`.
_WATCHED = [_HOME / ".claude" / "CLAUDE.md", _HOME / ".codex", _HOME / ".agents", _HOME / ".claude" / "skills",
            _HOME / ".agents" / "skills",
            *[_HOME / folder / "skills" / name for folder in (".claude", ".agents") for name in SKILLS],
            *[Path(os.environ["CLAUDE_CONFIG_DIR"]) / name for name in ("CLAUDE.md", "skills")
              if os.environ.get("CLAUDE_CONFIG_DIR", "").strip()]]


def _stat_of(path: Path):
    try:
        found = os.lstat(path)
    except OSError:
        return None
    return found.st_size, found.st_mtime_ns


@pytest.fixture(autouse=True)
def _the_process_home_is_untouched():
    before = {str(path): _stat_of(path) for path in _WATCHED}
    yield
    after = {str(path): _stat_of(path) for path in _WATCHED}
    assert after == before, "a run wrote into the process's own home folder — inspect it; nothing was removed"


# ---- the vocabulary: the world ----------------------------------------------------------------------------------

def _write(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data if isinstance(data, bytes) else data.encode("utf-8"))


class World:
    """A project `proj` with one commit, published; its home and its `CODEX_HOME` beside it — all under ``tmp_path``."""

    def __init__(self, tmp_path: Path, engine: Path):
        self.base, self.engine = tmp_path, engine
        self.home, self.codex_home = tmp_path / "home", tmp_path / "codex-home"
        self.home.mkdir()
        self.project = tmp_path / "proj"
        self.store = tmp_path / "store"
        self.env = self.env_with_path(f"{engine}{os.pathsep}{os.environ['PATH']}")

    def env_with_path(self, path: str) -> dict:
        env = {k: v for k, v in os.environ.items()
               if not k.startswith("GIT_") and k not in ("SESSION_TRACKING_ROOT", "CLAUDE_CONFIG_DIR")}
        env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t",
                   GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t", HOME=str(self.home),
                   CODEX_HOME=str(self.codex_home), LOCALAPPDATA=str(self.home / "AppData" / "Local"), PATH=path)
        return env

    def run(self, *argv: str, env: dict = None, **kw) -> subprocess.CompletedProcess:
        """No terminal unless a test gives one: stdin is the null device. A run past ``PATIENCE`` is ``None``."""
        kw.setdefault("stdin", subprocess.DEVNULL)
        kw.setdefault("cwd", self.project)
        try:
            return subprocess.run(list(argv), env=env or self.env, capture_output=True, encoding="utf-8",
                                  timeout=PATIENCE, **kw)
        except subprocess.TimeoutExpired:
            return None

    def git(self, folder: Path, *args: str) -> str:
        done = subprocess.run(["git", *args], cwd=folder, env=self.env, capture_output=True, encoding="utf-8")
        assert done.returncode == 0, f"git {' '.join(args)} failed: {done.stderr}"
        return done.stdout

    def answer(self, *argv: str, env: dict = None, **kw) -> dict:
        """The JSON a command printed, with its exit code as ``rc`` and its stderr as ``stderr``."""
        done = self.run(*argv, env=env, **kw)
        assert done is not None, f"{' '.join(argv)} did not end within {PATIENCE} s"
        assert done.stdout.startswith("{"), f"no JSON (rc {done.returncode}): {done.stdout!r} {done.stderr!r}"
        return {**json.loads(done.stdout), "rc": done.returncode, "stderr": done.stderr}


def given_a_project(tmp_path: Path, engine: Path, name: str = "proj") -> World:
    world = World(tmp_path, engine)
    world.project = tmp_path / name
    world.project.mkdir()
    world.git(world.project, "init", "-q", "-b", "main")
    _write(world.project / "code.txt", "0\n")
    world.git(world.project, "add", "code.txt")
    world.git(world.project, "commit", "-q", "-m", "init")
    remote = tmp_path / "remote.git"
    world.git(tmp_path, "init", "-q", "--bare", str(remote))
    world.git(world.project, "remote", "add", "origin", str(remote))
    world.git(world.project, "push", "-q", "origin", "main")
    world.git(world.project, "remote", "set-head", "origin", "main")
    return world


def a_path_with(world: World, *programs: str) -> dict:
    """The world's environment with a PATH of the engine, a stub per program named, and git's folder — and nothing
    that answers to `claude` or `codex` besides the stubs."""
    stubs = world.base / "stubs"
    for program in programs:
        _write(stubs / program, "#!/bin/sh\nexit 0\n")
        (stubs / program).chmod(0o755)
    path = os.pathsep.join([str(world.engine), str(stubs), str(Path(shutil.which("git")).parent), "/bin"])
    strays = {p: shutil.which(p, path=path) for p in ("claude", "codex")
              if shutil.which(p, path=path) and Path(shutil.which(p, path=path)).parent != stubs}
    assert not strays, f"the PATH of the world finds a harness outside the stubs: {strays}"
    return world.env_with_path(path)


# ---- the vocabulary: the verbs ----------------------------------------------------------------------------------

def when_installed(world: World, *flags: str, env: dict = None, **kw) -> dict:
    return world.answer("st-tracking", "install", *flags, env=env, **kw)


def when_committed(world: World, *paths: str) -> None:
    world.git(world.project, "add", "--", *paths)
    world.git(world.project, "commit", "-q", "-m", "session tracking")


def when_the_command_next_prints_is_run(world: World, answer: dict, cwd: Path):
    """The `git -C … add …` that `next` prints, run as printed from ``cwd``; ``None`` when `next` prints none."""
    found = re.search(r"`(git -C [^`]*)`", answer.get("next", ""))
    return None if found is None else world.run(*shlex.split(found.group(1)), cwd=cwd)


# ---- the vocabulary: what is there ------------------------------------------------------------------------------

def tree_of(root: Path) -> dict:
    """Every entry under ``root``: a file's bytes (or its mode, when it cannot be read), a link's target, a folder
    ``None`` — a git directory's own ``index`` left out (a read may rewrite it; what it holds is asked of git)."""
    def held(path: Path):
        if path.is_symlink():
            return os.readlink(path)
        if path.is_dir():
            return None
        try:
            return path.read_bytes()
        except OSError:
            return ("cannot be read", path.lstat().st_mode)
    def kept(path: Path) -> bool:
        return not (path.name == "index" and (path.parent / "HEAD").is_file())
    return {p.relative_to(root).as_posix(): held(p) for p in sorted(root.rglob("*")) if kept(p)} if root.exists() else {}


def the_world_as_it_is(world: World) -> dict:
    """Everything below the world's folder — project, home, `CODEX_HOME`, store, remote — entry by entry; git's status
    and HEAD in the project."""
    status = world.git(world.project, "status", "--porcelain", "--untracked-files=all")
    return {"world": tree_of(world.base), "status": status, "head": world.git(world.project, "rev-parse", "HEAD")}


def then_refused_and_the_world_as_it_was(world: World, answer: dict, rc: int, status: str, words: str,
                                         before: dict) -> None:
    """The refusals' one verdict: refused with ``rc`` and ``status``, in its own ``words``; everything below the
    world's folder, git's status and HEAD as they were."""
    assert (answer["rc"], answer["status"]) == (rc, status), answer
    assert words in answer["reason"], answer["reason"]
    assert the_world_as_it_is(world) == before


# ==== git that gives no answer where a repository lies (A2; a state → verdict family) ================================

#: The refusal's own words, before git's.
GIT_GIVES_NO_ANSWER = "gives no answer for"


def a_path_without_git(world: World) -> dict:
    """The world's environment with a PATH of the engine and `env` alone: no `git` on it."""
    bare = world.base / "no-git-bin"
    bare.mkdir(exist_ok=True)
    if not (bare / "env").exists():
        (bare / "env").symlink_to(shutil.which("env"))
    return world.env_with_path(f"{world.engine}{os.pathsep}{bare}")


def git_that_cannot_be_started(world: World):
    """The project, and a PATH without git."""
    return world.project, a_path_without_git(world)


def a_git_file_naming_no_folder(world: World):
    """`broken/`, whose `.git` is a file naming a folder that is not there."""
    _write(world.base / "broken" / ".git", f"gitdir: {world.base / 'nowhere'}\n")
    return world.base / "broken", world.env


def a_repository_format_git_does_not_know(world: World):
    """`future/`, a repository whose format version git refuses."""
    world.git(world.base, "init", "-q", "future")
    world.git(world.base / "future", "config", "core.repositoryformatversion", "99")
    return world.base / "future", world.env


def a_repository_of_another_owner(world: World):
    """The project, as git sees a repository another user owns."""
    return world.project, dict(world.env, GIT_TEST_ASSUME_DIFFERENT_OWNER="1")


def a_git_link_to_nowhere(world: World):
    """`dangling/`, whose `.git` is a symbolic link to nothing (L04): a `.git` all the same."""
    (world.base / "dangling").mkdir()
    (world.base / "dangling" / ".git").symlink_to(world.base / "nowhere")
    return world.base / "dangling", world.env


GIT_UNANSWERED = [
    pytest.param(git_that_cannot_be_started, "No such file or directory", id="git-not-on-path"),
    pytest.param(a_git_file_naming_no_folder, "not a git repository", id="a-git-file-naming-no-folder"),
    pytest.param(a_repository_format_git_does_not_know, "Expected git repo version", id="an-unknown-format"),
    pytest.param(a_repository_of_another_owner, "dubious ownership", id="another-owner"),
    pytest.param(a_git_link_to_nowhere, "not a git repository", id="L04-a-git-link-to-nowhere"),
]


@pytest.mark.parametrize("build, words", GIT_UNANSWERED)
def test_git_that_gives_no_answer_where_a_repository_lies_is_refused_in_its_own_words(tmp_path, st_engine, build,
                                                                                      words):
    """Exit 2, git's words in the sentence; the world as it was."""
    world = given_a_project(tmp_path, st_engine)
    folder, env = build(world)
    before = the_world_as_it_is(world)

    answer = when_installed(world, "--harness", BOTH, env=env, cwd=folder)

    then_refused_and_the_world_as_it_was(world, answer, 2, "error", words, before)
    assert GIT_GIVES_NO_ANSWER in answer["reason"], answer["reason"]


def test_with_no_repository_above_and_no_git_only_the_home_folder_is_written(tmp_path, st_engine):
    """The control: no `.git` at or above the folder, no git — zero-footprint, as before."""
    world = given_a_project(tmp_path, st_engine)
    outside = world.base / "outside"
    outside.mkdir()

    answer = when_installed(world, "--harness", BOTH, env=a_path_without_git(world), cwd=outside)

    assert (answer["status"], answer["profile"]["name"]) == ("installed", "zero-footprint"), answer
    assert (tree_of(outside), (world.codex_home / "AGENTS.md").exists()) == ({}, True)


def test_a_differs_check_names_the_command_that_mends_it_and_that_command_does(tmp_path, st_engine):
    """N12 (V18), D-1 (check 4.1-5): a `differs` check names this command without `--check`; run as printed FROM
    ANOTHER FOLDER, it mends this repository — no rules file appears at home — and the check after it answers
    `checked`."""
    world = given_a_project(tmp_path, st_engine)
    then_committed_as_printed(world, when_installed(world, "--harness", BOTH))
    _write(world.home / ".claude" / "skills" / "session-resume" / "SKILL.md", "edited\n")
    elsewhere = world.base / "elsewhere"
    elsewhere.mkdir()

    differs = when_installed(world, "--check", "--harness", BOTH)
    named = re.findall(r"`(st-tracking install[^`]*)`", differs.get("next", ""))
    mended = [world.run(*shlex.split(command), cwd=elsewhere) for command in named]
    checked = when_installed(world, "--check", "--harness", BOTH)

    projects = [json.loads(run.stdout).get("project") if run.stdout.startswith("{") else None for run in mended]
    at_home = [path.exists() for path in (world.home / ".claude" / "CLAUDE.md", world.codex_home / "AGENTS.md")]
    assert (differs["status"], len(named), [run.returncode for run in mended], projects, at_home,
            checked["status"]) == ("differs", 1, [0], [str(world.project)], [False, False], "checked"), differs


def test_where_the_home_folder_is_the_repository_one_file_is_never_said_to_be_at_two_levels(tmp_path, st_engine):
    """K24, L01: `~/.claude/CLAUDE.md` and `~/.claude/skills` ARE the repository's — one file each, so a second
    install says nothing of two levels."""
    world = given_a_project(tmp_path, st_engine)
    env = a_home_that_is_the_repository(world)
    _write(world.project / ".claude" / "CLAUDE.md", "mine\n")

    first = when_installed(world, "--harness", "claude-code", env=env)
    second = when_installed(world, "--harness", "claude-code", env=env)

    assert (first["status"], second["status"], second["warnings"]) == ("installed", "installed", []), second


def test_a_checkout_that_holds_its_register_asks_no_other_branch(tmp_path, st_engine):
    """K46, the state of every published repository: the register committed and pushed, and a branch `side` that
    holds it too and moved on — a second install on `main` changes nothing."""
    world = given_a_project(tmp_path, st_engine)
    then_committed_as_printed(world, when_installed(world, "--harness", BOTH))
    world.git(world.project, "push", "-q", "origin", "main")
    world.git(world.project, "switch", "-q", "-c", "side")
    _write(world.project / "side.txt", "side\n")
    when_committed(world, "side.txt")
    world.git(world.project, "switch", "-q", "main")

    answer = when_installed(world, "--harness", BOTH)

    assert (answer["status"], sorted({p["action"] for p in answer.get("placements", [])})) == (
        "installed", ["unchanged"]), answer


def test_a_codex_home_with_a_tilde_is_read_below_the_home_folder(tmp_path, st_engine):
    """K45: `CODEX_HOME=~/cx` names `cx` below the home folder — never a folder `~` where the command runs."""
    world = given_a_project(tmp_path, st_engine)
    outside = world.base / "outside"
    outside.mkdir()

    answer = when_installed(world, "--harness", "codex", env=dict(world.env, CODEX_HOME="~/cx"), cwd=outside)

    assert (answer["status"], (world.home / "cx" / "AGENTS.md").is_file(), tree_of(outside)) == (
        "installed", True, {}), answer


def test_a_root_a_setting_names_is_no_new_tracking_folder_of_the_install(tmp_path, st_engine):
    """K50: `.tracking/` made the root by a setting, its files not committed — `next` names what the install placed,
    never the files of a root it did not make."""
    world = given_a_project(tmp_path, st_engine)
    shutil.copytree(ASSETS / "starter", world.project / ".tracking")
    world.git(world.project, "config", "sessiontracking.root", str(world.project / ".tracking"))

    answer = when_installed(world, "--harness", "codex")

    assert (answer["status"], "AGENTS.md" in answer["next"], ".tracking" in answer["next"]) == (
        "installed", True, False), answer


def a_path_whose_git_fails_on(world: World, subcommand: str) -> dict:
    """The world's environment with a `git` first on PATH that fails whenever ``subcommand`` is asked, and is git
    else."""
    stubs = world.base / "git-stub"
    _write(stubs / "git", f'#!/bin/sh\nfor a in "$@"; do [ "$a" = {subcommand} ] && {{ echo "stub: {subcommand} '
                          f'fails" >&2; exit 128; }}; done\nexec {shlex.quote(shutil.which("git"))} "$@"\n')
    (stubs / "git").chmod(0o755)
    return world.env_with_path(os.pathsep.join([str(stubs), str(world.engine), os.environ["PATH"]]))


def test_git_failing_after_the_writes_is_an_install_whose_next_says_what_is_not_known(tmp_path, st_engine):
    """N9 (V12): git that fails only after the writes — `installed`, exit 0, every file there, and `next` says what
    is not known in git's words."""
    world = given_a_project(tmp_path, st_engine)

    answer = when_installed(world, "--harness", BOTH, env=a_path_whose_git_fails_on(world, "status"))

    said = answer.get("next", "")
    assert (answer["rc"], answer["status"], "what is left to commit is not known" in said, "stub: status fails" in said,
            (world.project / ".tracking" / "handoff" / "registry.yaml").is_file()) == (0, "installed", True, True, True), \
        answer


def a_clone_on_a_store(world: World) -> None:
    """A clone `st-tracking init` points at a store it made."""
    made = world.answer("st-tracking", "init", "--external", str(world.store))
    assert made["status"] == "created", made


def no_store(world: World) -> None:
    """The repository as it is: no store, no register."""


ZERO_FOOTPRINT_NEXT = [
    pytest.param(no_store, ["--profile", "zero-footprint"], 1, id="named-where-no-store-is"),
    pytest.param(a_clone_on_a_store, [], 0, id="a-clone-on-a-store"),
]


@pytest.mark.parametrize("build, flags, count", ZERO_FOOTPRINT_NEXT)
def test_a_zero_footprint_install_where_no_store_is_says_so_and_what_makes_one(tmp_path, st_engine, build, flags,
                                                                               count):
    """N8 (V10): `next` says the clone points at no store, and the command it names, run as printed, makes one;
    a clone on a store hears nothing of it."""
    world = given_a_project(tmp_path, st_engine)
    build(world)

    answer = when_installed(world, *flags, "--harness", BOTH)
    named = re.findall(r"`(st-tracking init --external [^`]*)`", answer.get("next", ""))
    runs = [] if count == 0 else [world.run(*shlex.split(command.replace("<folder>", str(world.store))))
                                  for command in named]

    made = [json.loads(run.stdout).get("status") for run in runs if run.stdout.startswith("{")]
    assert (answer["status"], answer["profile"]["name"], "This clone points at no tracking store" in answer.get(
        "next", ""), len(named), made) == ("installed", "zero-footprint", bool(count), count, ["created"] * count), answer


# ==== what the install refuses before its first write (a state → verdict family) =====================================

#: The refusals' own words.
NAMED_HERE_BY_CONFIG = "is the tracking root, named by git config sessiontracking.root, and holds no register"
HOME_INSIDE = "the zero-footprint profile writes not one byte there, and $HOME is inside it"
CODEX_HOME_INSIDE = "the zero-footprint profile writes not one byte there, and $CODEX_HOME is inside it"
CANNOT_BE_READ = "CLAUDE.md cannot be read (Permission denied): the install reads each file it places before it writes"
NAMED_HERE_BY_VARIABLE = "is the tracking root, named by $SESSION_TRACKING_ROOT, and holds no register"
HOME_BLOCK = ("holds the session-tracking rules block: this machine tracks some project in an external store, and this "
              "repository holds no register and names no store")


def a_setting_naming_an_empty_folder_here(world: World) -> dict:
    """`git config sessiontracking.root` names `notes/`, a folder of the repository with no register."""
    (world.project / "notes").mkdir()
    world.git(world.project, "config", "sessiontracking.root", str(world.project / "notes"))
    return world.env


def the_variable_naming_an_empty_folder_here(world: World) -> dict:
    """`$SESSION_TRACKING_ROOT` names `notes/`, a folder of the repository with no register."""
    (world.project / "notes").mkdir()
    return dict(world.env, SESSION_TRACKING_ROOT=str(world.project / "notes"))


def a_home_that_is_the_repository(world: World) -> dict:
    return dict(world.env, HOME=str(world.project))


def a_codex_home_in_the_repository(world: World) -> dict:
    return dict(world.env, CODEX_HOME=str(world.project / "codex"))


def a_claude_md_that_cannot_be_read(world: World) -> dict:
    _write(world.project / "CLAUDE.md", "mine\n")
    (world.project / "CLAUDE.md").chmod(0)
    return world.env


def a_gitignore(text: str):
    """A builder: the project's `.gitignore` holding ``text``, committed."""
    def build(world: World) -> dict:
        _write(world.project / ".gitignore", text)
        when_committed(world, ".gitignore")
        return world.env
    return build


def another_branch_holding_a_register(world: World, *, only_on_the_remote: bool = False) -> dict:
    """`tracked`, a branch whose install was committed; the checkout back on `main`, which holds none. With
    ``only_on_the_remote``: `tracked` pushed and its local branch deleted — `origin/tracked` alone holds it."""
    world.git(world.project, "switch", "-q", "-c", "tracked")
    done = when_installed(world, "--harness", BOTH)
    when_committed(world, ".tracking", "CLAUDE.md", "AGENTS.md")
    world.git(world.project, "switch", "-q", "main")
    if only_on_the_remote:
        world.git(world.project, "push", "-q", "origin", "tracked")
        world.git(world.project, "branch", "-q", "-D", "tracked")
    assert done["status"] == "installed", done
    return world.env


def a_remote_branch_holding_a_register(world: World) -> dict:
    return another_branch_holding_a_register(world, only_on_the_remote=True)


def a_claude_md_that_cannot_be_read_and_codex_alone_on_path(world: World) -> dict:
    """K05: no harness named; `CLAUDE.md` cannot be read — the choice reads it, so it is refused there."""
    a_claude_md_that_cannot_be_read(world)
    return a_path_with(world, "codex")


def git_that_fails_on_check_ignore(world: World) -> dict:
    return a_path_whose_git_fails_on(world, "check-ignore")


def a_detached_head_before_main_got_its_register(world: World) -> dict:
    """L09: `main` holds a committed register; the checkout is its parent, detached — `main` is another branch."""
    then_committed_as_printed(world, when_installed(world, "--harness", "codex"))
    world.git(world.project, "checkout", "-q", "--detach", "HEAD~1")
    return world.env


def two_branches_holding_a_register(world: World) -> dict:
    """L10: `tracked` and `tracked2` both hold one; the checkout on `main`, which holds none."""
    world.git(world.project, "switch", "-q", "-c", "tracked")
    then_committed_as_printed(world, when_installed(world, "--harness", "codex"))
    world.git(world.project, "branch", "tracked2")
    world.git(world.project, "switch", "-q", "main")
    return world.env


def a_block_in_claude_codes_home_rules_file(world: World) -> dict:
    """`~/.claude/CLAUDE.md` holds our block: this machine already tracks some project (N7)."""
    _write(world.home / ".claude" / "CLAUDE.md", f"mine\n\n{BLOCK}\n")
    return world.env


def a_block_in_codexs_home_rules_file(world: World) -> dict:
    _write(world.codex_home / "AGENTS.md", f"{BLOCK}\n")
    return world.env


def a_home_block_and_two_harnesses_on_path(world: World) -> dict:
    """The first screen of a bare run: no `--harness`, both programs on PATH, a block at home."""
    a_block_in_claude_codes_home_rules_file(world)
    return a_path_with(world, "claude", "codex")


REFUSALS = [
    pytest.param(a_setting_naming_an_empty_folder_here, ["--harness", BOTH], 1, "layout_error", NAMED_HERE_BY_CONFIG,
                 id="a-root-named-here-by-config-holding-no-register"),
    pytest.param(the_variable_naming_an_empty_folder_here, ["--harness", BOTH], 1, "layout_error",
                 NAMED_HERE_BY_VARIABLE, id="a-root-named-here-by-the-variable-holding-no-register"),
    pytest.param(a_setting_naming_an_empty_folder_here, ["--check", "--harness", BOTH], 1, "layout_error",
                 NAMED_HERE_BY_CONFIG, id="the-same-checked"),
    pytest.param(a_setting_naming_an_empty_folder_here, ["--check", "--harness", BOTH, "--profile", "zero-footprint"], 1,
                 "layout_error", NAMED_HERE_BY_CONFIG, id="the-same-checked-under-zero-footprint"),
    pytest.param(a_home_that_is_the_repository, ["--harness", BOTH, "--profile", "zero-footprint"], 1, "profile_error",
                 HOME_INSIDE, id="zero-footprint-with-home-the-repository"),
    pytest.param(a_codex_home_in_the_repository, ["--harness", "codex", "--profile", "zero-footprint"], 1,
                 "profile_error", CODEX_HOME_INSIDE, id="zero-footprint-with-codex-home-in-the-repository"),
    pytest.param(a_claude_md_that_cannot_be_read, ["--harness", BOTH], 1, "read_error", CANNOT_BE_READ,
                 id="a-file-that-cannot-be-read"),
    pytest.param(a_claude_md_that_cannot_be_read, ["--check", "--harness", BOTH], 1, "read_error", CANNOT_BE_READ,
                 id="a-file-that-cannot-be-read-checked"),
    pytest.param(a_claude_md_that_cannot_be_read, ["--dry-run", "--harness", BOTH], 1, "read_error", CANNOT_BE_READ,
                 id="a-file-that-cannot-be-read-dry-run"),
    pytest.param(a_gitignore(".tracking/\n"), ["--harness", BOTH], 1, "layout_error",
                 "git ignores .tracking/ (.gitignore:1: .tracking/)", id="a-new-tracking-folder-git-ignores"),
    pytest.param(a_gitignore("x\n.*\n!.gitignore\n"), ["--dry-run", "--harness", BOTH], 1, "layout_error",
                 "git ignores .tracking/ (.gitignore:2: .*)", id="a-new-tracking-folder-every-dot-folder-rule-ignores"),
    pytest.param(a_gitignore("handoff/\n"), ["--harness", BOTH], 1, "layout_error",
                 "git ignores .tracking/handoff/ (.gitignore:1: handoff/)", id="a-rule-that-hides-the-register-folder"),
    pytest.param(another_branch_holding_a_register, ["--harness", BOTH], 1, "layout_error",
                 "tracked holds .tracking/handoff/registry.yaml: another branch of this clone already tracks in "
                 ".tracking/", id="another-branch-holds-a-register"),
    pytest.param(a_remote_branch_holding_a_register, ["--harness", BOTH], 1, "layout_error",
                 "Merge origin/tracked into this branch, then run again.", id="a-remote-tracking-branch-holds-one"),
    pytest.param(a_block_in_claude_codes_home_rules_file, ["--harness", BOTH], 1, "profile_error", HOME_BLOCK,
                 id="N7-a-new-repository-beside-a-home-block"),
    pytest.param(a_block_in_claude_codes_home_rules_file, ["--check", "--harness", BOTH], 1, "profile_error",
                 HOME_BLOCK, id="N7-the-same-checked"),
    pytest.param(a_block_in_claude_codes_home_rules_file, ["--dry-run", "--harness", BOTH], 1, "profile_error",
                 HOME_BLOCK, id="N7-the-same-dry-run"),
    pytest.param(a_block_in_codexs_home_rules_file, ["--harness", "claude-code"], 1, "profile_error", HOME_BLOCK,
                 id="N7-any-harnesss-home-file"),
    pytest.param(a_home_block_and_two_harnesses_on_path, ["--dry-run"], 1, "profile_error", HOME_BLOCK,
                 id="N7-before-the-harnesses-are-asked"),
    pytest.param(a_claude_md_that_cannot_be_read_and_codex_alone_on_path, ["--dry-run"], 1, "read_error", CANNOT_BE_READ,
                 id="K05-an-unreadable-rules-file-refuses-the-choice"),
    pytest.param(git_that_fails_on_check_ignore, ["--harness", BOTH], 2, "error",
                 "git check-ignore gives no answer in", id="K26-git-that-fails-asked-what-it-ignores"),
    pytest.param(a_home_that_is_the_repository, ["--harness", BOTH, "--profile", "zero-footprint"], 1, "profile_error",
                 "Run with $HOME outside the repository, or without --profile.", id="K44-the-remedy-of-a-named-profile"),
    pytest.param(a_detached_head_before_main_got_its_register, ["--harness", "codex"], 1, "layout_error",
                 "main holds .tracking/handoff/registry.yaml", id="L09-a-detached-head-has-no-branch-of-its-own"),
    pytest.param(two_branches_holding_a_register, ["--harness", "codex"], 1, "layout_error",
                 "tracked, tracked2 hold .tracking/handoff/registry.yaml", id="L10-every-branch-that-holds-one-is-named"),
]


@pytest.mark.parametrize("build, flags, rc, status, words", REFUSALS)
def test_each_refusal_is_said_in_its_own_words_and_changes_nothing(tmp_path, st_engine, build, flags, rc, status,
                                                                    words):
    """Refused before anything changes."""
    world = given_a_project(tmp_path, st_engine)
    env = build(world)
    before = the_world_as_it_is(world)

    answer = when_installed(world, *flags, env=env)

    then_refused_and_the_world_as_it_was(world, answer, rc, status, words, before)


def _tracking_taken_out(world: World) -> None:
    world.git(world.project, "rm", "-rq", "AGENTS.md", ".tracking")
    world.git(world.project, "commit", "-q", "-m", "taken out")


def tracking_taken_out_with_a_branch_left_behind(world: World) -> None:
    """Installed for Codex and committed; `old` branched there; then tracking taken out of `main`."""
    then_committed_as_printed(world, when_installed(world, "--harness", "codex"))
    world.git(world.project, "branch", "old")
    _tracking_taken_out(world)


def tracking_taken_out_after_it_was_pushed(world: World) -> None:
    """Installed for Codex, committed and pushed; then tracking taken out of `main` — `origin/main` still holds it."""
    then_committed_as_printed(world, when_installed(world, "--harness", "codex"))
    world.git(world.project, "push", "-q", "origin", "main")
    _tracking_taken_out(world)


MERGED_ALREADY = [
    pytest.param(tracking_taken_out_with_a_branch_left_behind, id="a-local-branch-behind-this-one"),
    pytest.param(tracking_taken_out_after_it_was_pushed, id="the-remote-branch-behind-this-one"),
]


@pytest.mark.parametrize("build", MERGED_ALREADY)
def test_a_branch_whose_register_this_branch_already_holds_in_its_history_does_not_stop_the_install(tmp_path,
                                                                                                   st_engine, build):
    """N6 (V9): merging a ref already in HEAD's history brings nothing back — it counts for no other branch, so the
    check answers `differs` and the install goes on."""
    world = given_a_project(tmp_path, st_engine)
    build(world)

    checked = when_installed(world, "--check", "--harness", "codex")
    installed = when_installed(world, "--harness", "codex")

    assert ((checked["rc"], checked["status"]), installed["status"]) == ((1, "differs"), "installed"), (checked,
                                                                                                        installed)


def test_beside_a_home_block_a_repository_that_holds_its_register_needs_no_profile_named(tmp_path, st_engine):
    """N7's control: once the in-repo way is taken and committed, the repository holds a register — a bare install
    and a bare check go on as before."""
    world = given_a_project(tmp_path, st_engine)
    _write(world.home / ".claude" / "CLAUDE.md", f"{BLOCK}\n")
    first = when_installed(world, "--profile", "in-repo", "--harness", BOTH)
    when_committed(world, ".tracking", "CLAUDE.md", "AGENTS.md")

    again = when_installed(world, "--harness", BOTH)
    checked = when_installed(world, "--check", "--harness", BOTH)

    assert (first["status"], again["status"], (checked["rc"], checked["status"])) == (
        "installed", "installed", (0, "checked")), (again, checked)


#: Which of the three commands N7's refusal names a way on runs, and the profile it ends in.
WAYS_ON = [
    pytest.param((0, 1), "zero-footprint", id="point-the-clone-at-a-store-then-install"),
    pytest.param((2,), "in-repo", id="install-in-repo-by-name"),
]


def when_the_commands_named_are_run(world: World, commands: list, taken: tuple) -> list:
    """The commands ``taken`` of ``commands``, as printed — `<folder>` a store beside the project — from a folder
    beside the project (D-1: a printed command works from any folder); none when the refusal did not name three."""
    store, elsewhere = str(world.base / "store"), world.base / "elsewhere"
    elsewhere.mkdir(exist_ok=True)
    return [world.run(*shlex.split(commands[i].replace("<folder>", store)), cwd=elsewhere) for i in taken] \
        if len(commands) == 3 else []


@pytest.mark.parametrize("taken, profile", WAYS_ON)
def test_a_new_repository_beside_a_home_block_is_refused_and_each_way_on_it_names_works(tmp_path, st_engine, taken,
                                                                                         profile):
    """N7: refused with three whole commands — a store, then the install; or the install in-repo by name — and each
    way, run as printed from another folder, ends installed under its profile, in this repository (D-1)."""
    world = given_a_project(tmp_path, st_engine)
    _write(world.home / ".claude" / "CLAUDE.md", f"{BLOCK}\n")

    refused = when_installed(world, "--harness", BOTH)
    commands = re.findall(r"`(st-tracking [^`]*)`", refused.get("reason", ""))
    runs = when_the_commands_named_are_run(world, commands, taken)

    last = json.loads(runs[-1].stdout) if runs and runs[-1].stdout.startswith("{") else {}
    assert (refused["status"], len(commands), [run.returncode for run in runs], last.get("status"),
            last.get("profile", {}).get("name"), last.get("project")) == (
        "profile_error", 3, [0] * len(taken), "installed", profile, str(world.project)), (refused, commands)


# ---- a link loop on the way to a placement (N10, V13; a state → verdict family): each builder returns the loop's
# path below the world's folder

def a_skills_folder_that_loops(world: World) -> str:
    (world.project / ".claude").mkdir()
    (world.project / ".claude" / "skills").symlink_to("skills")
    return "proj/.claude/skills"


def a_claude_folder_that_loops(world: World) -> str:
    (world.project / ".claude").symlink_to(".claude")
    return "proj/.claude"


def a_rules_file_that_loops(world: World) -> str:
    (world.project / "CLAUDE.md").symlink_to("CLAUDE.md")
    return "proj/CLAUDE.md"


def a_home_claude_folder_that_loops(world: World) -> str:
    (world.home / ".claude").symlink_to(".claude")
    return "home/.claude"


LOOPS = [
    pytest.param(a_skills_folder_that_loops, ["--harness", "claude-code", "--level", "project"], id="a-skills-folder"),
    pytest.param(a_claude_folder_that_loops, ["--harness", "claude-code", "--level", "project"], id="the-claude-folder"),
    pytest.param(a_rules_file_that_loops, ["--harness", "claude-code"], id="a-rules-file"),
    pytest.param(a_home_claude_folder_that_loops, ["--harness", "claude-code"], id="the-home-claude-folder"),
]


@pytest.mark.parametrize("build, flags", LOOPS)
def test_a_link_loop_on_the_way_to_a_placement_is_a_folder_refused_naming_it(tmp_path, st_engine, build, flags):
    """N10: `folder_error`, the loop's own path first in the sentence; the world as it was."""
    world = given_a_project(tmp_path, st_engine)
    loop = world.base / build(world)
    before = the_world_as_it_is(world)

    answer = when_installed(world, *flags)

    then_refused_and_the_world_as_it_was(world, answer, 1, "folder_error",
                                         f"{loop}: a symbolic link loop lies on the way", before)


def test_a_root_named_here_that_holds_a_register_is_installed_on_and_gets_no_tracking_folder(tmp_path, st_engine):
    """The control: the setting names a folder of the repository that holds a schema-2 register."""
    world = given_a_project(tmp_path, st_engine)
    shutil.copytree(ASSETS / "starter", world.project / "notes")
    world.git(world.project, "config", "sessiontracking.root", str(world.project / "notes"))

    answer = when_installed(world, "--harness", BOTH)

    assert (answer["status"], answer["profile"]["name"]) == ("installed", "in-repo"), answer
    assert {p["kind"] for p in answer["placements"]} == {"rules", "skill"}, answer
    assert not (world.project / ".tracking").exists()


def test_a_home_that_is_the_repository_takes_the_in_repo_profile_when_none_is_named(tmp_path, st_engine):
    """The control: in-repo, found; the rules and the skills are placed in the repository."""
    world = given_a_project(tmp_path, st_engine)

    answer = when_installed(world, "--harness", "claude-code", env=a_home_that_is_the_repository(world))

    assert (answer["status"], answer["profile"]["name"]) == ("installed", "in-repo"), answer
    assert (world.project / ".claude" / "skills" / "session-resume" / "SKILL.md").is_file()


# ==== a write cut off (A4, A6; a state → verdict family) ==============================================================

#: A process that runs `st-tracking` and, at the flush to disk of the file NAMED (or of its temp file), either DIES
#: — half of what it wrote kept, as a kill -9 or a power cut leaves it — or FAILS as a full disk does. Linux: it
#: names the file by `/proc/self/fd`.
CUT_OFF_AT = r'''
import errno, os, runpy, sys
name, how = sys.argv[1], sys.argv[2]
flush = os.fsync
def fsync(fd):
    if os.path.basename(os.readlink(f"/proc/self/fd/{fd}")) in (name, name + ".st-tmp"):
        if how == "dies":
            os.ftruncate(fd, os.fstat(fd).st_size // 2)
            os._exit(137)
        raise OSError(errno.ENOSPC, "No space left on device (made by the test)")
    return flush(fd)
os.fsync = fsync
sys.argv = ["st-tracking", *sys.argv[3:]]
runpy.run_module("sessiontracking.store.cli", run_name="__main__")
'''
DIES, FAILS = "dies", "fails"
needs_proc = pytest.mark.skipif(not Path("/proc/self/fd").is_dir(), reason="names a file by /proc/self/fd")


def when_installed_and_cut_off_at(world: World, name: str, how: str, *flags: str):
    """The install, run so that it ``how``s at the file ``name``: its process (``None`` when it hung)."""
    env = dict(world.env, PYTHONPATH=str(SRC))
    return world.run(sys.executable, "-B", "-c", CUT_OFF_AT, name, how, "install", *flags, env=env)


CUT_OFF = [
    pytest.param("CLAUDE.md", "CLAUDE.md", id="a-rules-file"),
    pytest.param("context.md", ".tracking/context.md", id="a-tracking-file"),
    pytest.param("registry.yaml", ".tracking/handoff/registry.yaml", id="the-register"),
]


def then_cut_off_and_completed_by_the_same_command(world: World, final: str, cut, absent_after_cut: bool, again: dict,
                                                    checked: dict) -> None:
    """The cut's one verdict: the process died; nothing lay under the final name after it; the same command
    completed it; the check holds."""
    assert cut is not None, "the run that was cut off did not end"
    assert cut.returncode == 137, (cut.returncode, cut.stdout, cut.stderr)
    assert absent_after_cut, f"{final} lay under its final name after the cut"
    assert again["status"] == "installed", again
    assert (checked["rc"], checked["status"]) == (0, "checked"), checked


@needs_proc
@pytest.mark.parametrize("name, final", CUT_OFF)
def test_a_write_cut_off_leaves_the_old_state_and_the_same_command_completes_it(tmp_path, st_engine, name, final):
    """A kill mid-write: the old state or the whole file, never half of it."""
    world = given_a_project(tmp_path, st_engine)

    cut = when_installed_and_cut_off_at(world, name, DIES, "--harness", BOTH)
    absent_after_cut = not os.path.lexists(world.project / final)
    again = when_installed(world, "--harness", BOTH)
    checked = when_installed(world, "--check", "--harness", BOTH)

    then_cut_off_and_completed_by_the_same_command(world, final, cut, absent_after_cut, again, checked)


# ==== R1: what the check calls the same, an install leaves (a state → verdict family) ================================

def a_skill_installed_then_put_in_crlf(world: World) -> Path:
    """The home skill `session-resume` for Claude Code, its line ends made CRLF after an install."""
    done = when_installed(world, "--harness", BOTH)
    assert done["status"] == "installed", done
    skill = world.home / ".claude" / "skills" / "session-resume" / "SKILL.md"
    skill.write_bytes(skill.read_bytes().replace(b"\n", b"\r\n"))
    return skill


def a_crlf_rules_file_whose_block_is_in_lf(world: World) -> Path:
    """`CLAUDE.md` in CRLF but for today's block, whose lines end in LF."""
    _write(world.project / "CLAUDE.md", b"mine\r\n\r\n" + BLOCK.encode() + b"\n")
    return world.project / "CLAUDE.md"


SAME_BUT_FOR_LINE_ENDS = [
    pytest.param(a_skill_installed_then_put_in_crlf, id="a-skill"),
    pytest.param(a_crlf_rules_file_whose_block_is_in_lf, id="a-block"),
]


@pytest.mark.parametrize("build", SAME_BUT_FOR_LINE_ENDS)
def test_what_the_check_calls_the_same_an_install_leaves_with_no_backup(tmp_path, st_engine, build):
    """R1: one comparison, line ends aside, for the check and the install."""
    world = given_a_project(tmp_path, st_engine)
    path = build(world)
    before = path.read_bytes()

    installed = when_installed(world, "--harness", BOTH)
    checked = when_installed(world, "--check", "--harness", BOTH)

    action = next((p["action"] for p in installed.get("placements", []) if p["path"] == str(path)), None)
    assert (path.read_bytes(), path.with_name(path.name + ".bak").exists(), action, checked["status"]) == (
        before, False, "unchanged", "checked"), installed


def test_a_skill_that_is_not_utf8_is_replaced_and_kept_byte_for_byte(tmp_path, st_engine):
    """A skill is copied as bytes, and so is its backup: nothing is refused for its encoding."""
    world = given_a_project(tmp_path, st_engine)
    skill = world.home / ".claude" / "skills" / "session-resume" / "SKILL.md"
    _write(skill, b"caf\xe9\n")

    answer = when_installed(world, "--harness", "claude-code")

    assert (answer["status"], skill.with_name("SKILL.md.bak").read_bytes(), skill.read_bytes()) == (
        "installed", b"caf\xe9\n", (ASSETS / "skills" / "session-resume" / "SKILL.md").read_bytes()), answer


@needs_proc
def test_a_failure_after_a_backup_names_the_backup_and_the_rerun_keeps_a_second(tmp_path, st_engine):
    """A6: the sentence of a failure names the `.bak` it made; the same command completes it with a `.bak-2`."""
    world = given_a_project(tmp_path, st_engine)
    skill = world.home / ".claude" / "skills" / "session-handoff" / "SKILL.md"
    _write(skill, b"edited\n")

    cut = when_installed_and_cut_off_at(world, "SKILL.md", FAILS, "--harness", "claude-code")
    failed = json.loads(cut.stdout) if cut is not None and cut.stdout.startswith("{") else {}
    again = when_installed(world, "--harness", "claude-code")

    assert (failed.get("status"), f"{skill}.bak (what {skill} held)" in failed.get("reason", "")) == ("failed", True), \
        failed
    assert (again["status"], skill.with_name("SKILL.md.bak-2").read_bytes()) == ("installed", b"edited\n"), again



# ==== A5: a placed file git ignores (a story) =========================================================================

def test_a_rules_file_git_ignores_is_installed_and_named_in_the_warnings_not_in_the_commit(tmp_path, st_engine):
    """People ignore a `CLAUDE.md` on purpose: installed, said, and left out of `git add`."""
    world = given_a_project(tmp_path, st_engine)
    a_gitignore("*.md\n")(world)

    answer = when_installed(world, "--harness", BOTH)

    ignored = [w for w in answer.get("warnings", []) if w.startswith("git ignores ")]
    assert (answer["status"], len(ignored), all(".gitignore:1: *.md" in w for w in ignored)) == ("installed", 2, True), \
        answer
    assert ("CLAUDE.md" in answer["next"], "AGENTS.md" in answer["next"]) == (False, False), answer["next"]


# ==== A7, V1: `next` is asked of git, and the command it prints works from any folder (stories) ==========================

NOTHING_LEFT = "Nothing the install places in the repository is left to commit. `st-resume` prints where things stand."
#: How `next` names what is left to commit (N12: a file a harness is led through is not one the install places).
NOT_COMMITTED_YET = "Not committed yet, of the files the install places, or that lead a harness to them: "


def then_committed_as_printed(world: World, answer: dict) -> str:
    """The command `next` printed, run from the world's folder, then a commit: git's status after it (`""`: clean)."""
    added = when_the_command_next_prints_is_run(world, answer, cwd=world.base)
    assert added is not None and added.returncode == 0, (answer.get("next"), added and added.stderr)
    world.git(world.project, "commit", "-q", "-m", "as printed")
    return world.git(world.project, "status", "--porcelain", "--untracked-files=all")


def test_from_a_subfolder_of_a_path_with_a_space_and_a_quote_the_printed_command_commits_every_placed_file(
        tmp_path, st_engine):
    """A7: `git -C <top> add …`, each part quoted."""
    world = given_a_project(tmp_path, st_engine, name="a b'c")
    (world.project / "sub").mkdir()

    answer = when_installed(world, "--harness", BOTH, cwd=world.project / "sub")

    assert (answer["status"], then_committed_as_printed(world, answer)) == ("installed", ""), answer


@needs_proc
def test_a_rerun_after_a_failure_names_what_the_first_run_wrote_too(tmp_path, st_engine):
    """V1: the rules files the first run wrote are named by the run that completes it."""
    world = given_a_project(tmp_path, st_engine)
    when_installed_and_cut_off_at(world, ".gitignore", FAILS, "--harness", BOTH)

    again = when_installed(world, "--harness", BOTH)

    assert ("CLAUDE.md, AGENTS.md" in again["next"], then_committed_as_printed(world, again)) == (True, ""), again


def test_a_second_run_before_the_commit_names_every_file_and_a_third_after_it_none(tmp_path, st_engine):
    """V1: the second run changed nothing and still names all; once committed, nothing is left."""
    world = given_a_project(tmp_path, st_engine)
    when_installed(world, "--harness", BOTH)

    second = when_installed(world, "--harness", BOTH)
    status = then_committed_as_printed(world, second)
    third = when_installed(world, "--harness", BOTH)

    assert (".tracking/handoff/registry.yaml" in second["next"], "only once its register is committed" in
            second["next"], status) == (True, True, ""), second
    assert third["next"].startswith(NOTHING_LEFT), third


def test_once_the_register_is_committed_the_tracking_files_are_the_users_work_in_progress(tmp_path, st_engine):
    """H11 (a): a tracking file edited after the commit is not named — a handoff commits it; the rules still are."""
    world = given_a_project(tmp_path, st_engine)
    then_committed_as_printed(world, when_installed(world, "--harness", BOTH))
    with (world.project / ".tracking" / "context.md").open("ab") as edited:
        edited.write(b"mine\n")

    answer = when_installed(world, "--harness", BOTH)

    assert answer["next"].startswith(NOTHING_LEFT), answer


def test_a_rules_file_the_user_edited_is_named_in_words_that_stay_true(tmp_path, st_engine):
    """The install cannot tell its own change from the user's: it says what git says."""
    world = given_a_project(tmp_path, st_engine)
    then_committed_as_printed(world, when_installed(world, "--harness", BOTH))
    with (world.project / "CLAUDE.md").open("ab") as edited:
        edited.write(b"mine\n")

    answer = when_installed(world, "--harness", BOTH)

    assert answer["next"].startswith(f"{NOT_COMMITTED_YET}CLAUDE.md. "), answer


def test_a_backup_in_the_repository_is_named_as_one_not_to_commit(tmp_path, st_engine):
    """`--level project`: a committed skill edited and committed; the install keeps it as `.bak`, not to be added."""
    world = given_a_project(tmp_path, st_engine)
    then_committed_as_printed(world, when_installed(world, "--harness", "claude-code", "--level", "project"))
    skill = world.project / ".claude" / "skills" / "session-resume" / "SKILL.md"
    skill.write_bytes(b"edited\n")
    when_committed(world, ".claude")

    answer = when_installed(world, "--harness", "claude-code", "--level", "project")

    said = ".claude/skills/session-resume/SKILL.md.bak keeps what was there before: it is not one to commit."
    assert (said in answer["next"], then_committed_as_printed(world, answer)) == (
        True, "?? .claude/skills/session-resume/SKILL.md.bak\n"), answer


def test_a_folder_link_out_of_the_repository_is_named_and_the_command_next_prints_commits_the_link(tmp_path,
                                                                                                    st_engine):
    """N4 (V5): `.claude` links out of the repository — each placement through it names where it was written, the
    warnings say so, and the printed command commits the link."""
    world = given_a_project(tmp_path, st_engine)
    then_committed_as_printed(world, when_installed(world, "--harness", "codex"))
    outside = world.base / "dotfiles" / "claude"
    _write(outside / "CLAUDE.md", "theirs\n")
    (world.project / ".claude").symlink_to(outside)

    answer = when_installed(world, "--harness", "claude-code", "--level", "project")

    placed_outside = sorted(p.get("written_at", "") for p in answer.get("placements", [])
                            if p["path"].startswith(str(world.project / ".claude")))
    expected = sorted([str(outside / "CLAUDE.md"), *(str(outside / "skills" / name / "SKILL.md") for name in SKILLS)])
    said = sum("wrote at its target" in warning for warning in answer.get("warnings", []))
    assert (answer["status"], placed_outside, said, then_committed_as_printed(world, answer)) == (
        "installed", expected, 3, ""), answer


def test_an_uncommitted_link_to_a_file_of_the_repository_is_named_in_next_and_is_no_write_outside(tmp_path,
                                                                                                    st_engine):
    """N4 (V6) and its control: `CLAUDE.md` an uncommitted link to a committed file of the repository — no write
    outside, and `next` names the link itself, so the printed command commits it."""
    world = given_a_project(tmp_path, st_engine)
    _write(world.project / "docs" / "rules.md", "mine\n")
    when_committed(world, "docs/rules.md")
    (world.project / "CLAUDE.md").symlink_to("docs/rules.md")

    answer = when_installed(world, "--harness", "claude-code")

    rules = [p for p in answer.get("placements", []) if p["kind"] == "rules"]
    assert (answer["status"], [p.get("written_at") for p in rules],
            sum("wrote at its target" in warning for warning in answer.get("warnings", [])),
            "CLAUDE.md" in answer.get("next", "").split("`")[0], then_committed_as_printed(world, answer)) == (
        "installed", [None], 0, True, ""), answer


def test_a_claude_folder_linked_out_of_a_new_repository_is_no_store_and_the_install_is_in_repo(tmp_path,
                                                                                                st_engine):
    """N5 (V7): an external root is one a setting names — a `.claude` linked out of a new repository is an in-repo
    checkout: found in-repo, no store offered, committed as printed, then checked."""
    world = given_a_project(tmp_path, st_engine)
    dotfiles = world.base / "dotfiles" / "claude"
    dotfiles.mkdir(parents=True)
    (world.project / ".claude").symlink_to(dotfiles)

    answer = when_installed(world, "--harness", "claude-code")
    status_after_commit = then_committed_as_printed(world, answer)
    checked = when_installed(world, "--check", "--harness", "claude-code")

    assert (answer["status"], answer["profile"]["name"], answer["profile"]["why"],
            sum("init --external" in warning for warning in answer.get("warnings", [])), status_after_commit,
            (checked["rc"], checked["status"])) == ("installed", "in-repo", "found", 0, "?? .claude\n", (0, "checked")), \
        answer  # the link is the user's own: nothing was placed through it


def test_a_home_folder_reached_through_a_link_is_no_write_outside(tmp_path, st_engine):
    """N4's control: `HOME` names a link to the real home folder — the skills go there, and nothing is said of a
    write outside."""
    world = given_a_project(tmp_path, st_engine)
    real, linked = world.base / "real-home", world.base / "linked-home"
    real.mkdir()
    linked.symlink_to(real)

    answer = when_installed(world, "--harness", BOTH, env=dict(world.env, HOME=str(linked)))

    assert (answer["status"], [p["path"] for p in answer.get("placements", []) if "written_at" in p],
            sum("wrote at its target" in warning for warning in answer.get("warnings", [])),
            (real / ".claude" / "skills" / "session-resume" / "SKILL.md").is_file()) == ("installed", [], 0, True), \
        answer


def test_a_rules_file_git_ignores_is_left_out_of_the_printed_command_which_commits_the_rest(tmp_path, st_engine):
    """A5's control, to the next command: the printed `git add` works, and the tracking files are committed."""
    world = given_a_project(tmp_path, st_engine)
    a_gitignore("*.md\n")(world)

    answer = when_installed(world, "--harness", BOTH)

    assert then_committed_as_printed(world, answer) == "", answer
    assert "context.md" in world.git(world.project, "ls-files", ".tracking"), answer


# ==== A's rulings 1, 3, 4: `project`, and what `warnings` says of the checkout (a state → verdict family) ==============================

def a_store_moved_away(world: World) -> None:
    """A clone pointed at a store `st-tracking init` made, the store's folder then moved."""
    made = world.answer("st-tracking", "init", "--external", str(world.store))
    assert made["status"] == "created", made
    world.store.rename(world.base / "store-moved")


def two_registers(world: World) -> None:
    """The starter under `.tracking/`, committed, and a schema-1 register left under `.claude/`."""
    shutil.copytree(ASSETS / "starter", world.project / ".tracking")
    _write(world.project / ".tracking" / ".gitignore", IGNORE)
    _write(world.project / ".claude" / "handoff" / "registry.yaml", "roles: {}\n")
    when_committed(world, ".tracking", ".claude")


WARNED = [
    pytest.param(a_store_moved_away, "git config sessiontracking.root", id="a-store-that-cannot-be-used"),
    pytest.param(two_registers, "this checkout holds two registers: .tracking/handoff/registry.yaml is used",
                 id="two-registers"),
]


@pytest.mark.parametrize("build, words", WARNED)
def test_what_the_checkout_holds_is_said_in_the_warnings_and_the_install_goes_on(tmp_path, st_engine, build, words):
    """Exit 0, installed; ONE warning says it, in the words of the function that already says it."""
    world = given_a_project(tmp_path, st_engine)
    build(world)

    answer = when_installed(world, "--harness", BOTH)

    said = [warning for warning in answer.get("warnings", []) if words in warning]
    assert (answer["rc"], answer["status"], len(said)) == (0, "installed", 1), answer


def test_every_answer_names_the_project_it_took(tmp_path, st_engine):
    """From a subfolder, a check and a dry run: the top; outside any repository: null."""
    world = given_a_project(tmp_path, st_engine)
    (world.project / "sub").mkdir()
    outside = world.base / "outside"
    outside.mkdir()

    answers = [when_installed(world, *flags, "--harness", BOTH, cwd=cwd) for flags, cwd in (
        ((), world.project / "sub"), (("--check",), world.project), (("--dry-run",), outside))]

    assert [answer.get("project", "absent") for answer in answers] == [str(world.project), str(world.project), None], \
        answers



def test_a_register_only_the_checked_out_branch_holds_is_made_again_where_the_work_tree_lost_it(tmp_path, st_engine):
    """Q2's control: the branch checked out is no OTHER branch — its `.tracking/` moved off the disk is made again,
    byte for byte what it committed."""
    world = given_a_project(tmp_path, st_engine)
    then_committed_as_printed(world, when_installed(world, "--harness", BOTH))
    (world.project / ".tracking").rename(world.base / "tracking-moved-away")

    answer = when_installed(world, "--harness", BOTH)

    assert (answer["status"], world.git(world.project, "status", "--porcelain", "--untracked-files=all")) == (
        "installed", ""), answer


# ==== C-L4: the question is put only where it can be seen (a story with a pseudo-terminal) =============================

NO_TERMINAL = "no question can be put: stdin and stderr are not both a terminal"


def test_with_stdin_a_terminal_and_stderr_captured_nothing_is_asked_and_the_answer_comes_at_once(tmp_path, st_engine):
    """C-L4: the question would go where nobody sees it — `no_harness`, at once, stderr empty."""
    world = given_a_project(tmp_path, st_engine)
    main, child = pty.openpty()
    try:
        answer = when_installed(world, "--dry-run", env=a_path_with(world, "claude", "codex"), stdin=child)
    finally:
        os.close(main)
        os.close(child)

    assert (answer["rc"], answer["status"], answer["stderr"], NO_TERMINAL in answer["reason"]) == (
        2, "no_harness", "", True), answer



def test_a_rules_file_a_rule_takes_back_is_no_file_git_ignores(tmp_path, st_engine):
    """A5's filter: `*.md` then `!CLAUDE.md` — `check-ignore -v` prints the take-back rule too; only `AGENTS.md` is
    ignored, and `CLAUDE.md` is named in `next`."""
    world = given_a_project(tmp_path, st_engine)
    a_gitignore("*.md\n!CLAUDE.md\n")(world)

    answer = when_installed(world, "--harness", BOTH)

    ignored = [w for w in answer.get("warnings", []) if w.startswith("git ignores ")]
    assert (len(ignored), "AGENTS.md (.gitignore:1: *.md)" in "".join(ignored),
            f"{NOT_COMMITTED_YET}CLAUDE.md," in answer.get("next", "")) == (1, True, True), answer
