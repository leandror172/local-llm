"""`st-tracking install` through its launcher (session-arcs steps 4.1, 4.6; AB-D34): the stories, the refusals, the
harnesses, the rules block, the skills' backups, `--check` and `--dry-run`.

**Written in the executable-spec style (`docs/patterns/test-authoring-executable-spec.md`), triaged per test:**

- a new repository end to end; the second run; zero-footprint; a repository on `.tracking/`; an interrupted creation;
  a skill replaced twice — stories that vary a SEQUENCE of commands: `given_ / when_ / then_`;
- each refusal — a state → verdict family: builder nouns (`a_v11_register`, …), ONE verdict
  (`then_refused_and_the_world_as_it_was`), parametrized;
- the harnesses — a state → verdict family: a world and a PATH → the harnesses and why (`the_harnesses_named`);
  the two refusals without a choice are a second family with the refusal verdict;
- the rules block — a state → verdict family: the rules files before → their bytes after (`the_rules_files`);
- `--check` — a state → verdict family: a world → ONE verdict (`what_the_check_says`): exit, status, the placements
  that are not the same, the roles that do not resolve;
- `--dry-run` writes nothing — a structural one-off.

Every world has its own home folder and `CODEX_HOME` under `tmp_path`; `PATH` holds stubs for `claude` and `codex`
only where a test is about them (`a_path_with`, which FAILS when either name resolves elsewhere). The process's
own home is WATCHED, never cleaned: a stat of each folder this command writes into there, never a read or a listing.
Every world is built in the test's body; a helper FAILS, it never ERRORS. Self-contained on purpose: the mutation
tool copies one test file plus conftest.py.
"""

import json
import os
import pty
import re
import shlex
import shutil
import subprocess
from datetime import date
from pathlib import Path

import pytest

import sessiontracking
from sessiontracking.arc import ArcMeta
from sessiontracking.arcs.scaffold import scaffold_arc
from sessiontracking.register.registry_io import load_register

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="git not available")

# ---- the vocabulary: constants ----------------------------------------------------------------------------------

ASSETS = Path(sessiontracking.__file__).resolve().parent / "assets"
RULES_TEXT = (ASSETS / "rules" / "session-rules.md").read_bytes().decode("utf-8")
OPENING, CLOSING = "<!-- overlay:session-tracking v12 -->", "<!-- /overlay:session-tracking -->"
#: The block as the package's rules text makes it, LF line ends, no newline after it.
BLOCK = f"{OPENING}\n{RULES_TEXT.rstrip()}\n{CLOSING}"
V11_BLOCK = "<!-- overlay:session-tracking v11 -->\nthe old rules\n<!-- /overlay:session-tracking -->"
BOTH = "claude-code,codex"
SKILLS = ("session-handoff", "session-resume")
STARTER = [".gitignore", "context.md", "handoff/registry.yaml", "resume.yaml", "tasks.md"]
IGNORE = b"!*.md\n!*.yaml\nlocal/\n*.st-tmp\n"
NO_STUBS = ()

# The refusals' own words.
V11 = "this repository is on the v11 layout, which the overlay installer serves"
V11_FILES = "is a v11 tracking file, and this checkout holds no register"
FOREIGN = "holds no register and holds what is not the install's own (notes.md)"
NOT_UTF8 = "is not UTF-8 text"
OPENING_ALONE = "and no closing marker after it"
TWO_BLOCKS = "holds two session-tracking rules blocks"
LATER_VERSION = "holds v13 of the session-tracking rules block, and this package writes v12: update the package"
IN_CODE = "holds a session-tracking marker inside code (line 2): the install cannot tell an example from the block"
UNKNOWN = "--harness names cursor: the harnesses are claude-code, codex"
NOT_A_FOLDER = "is a file, where the install needs a folder"
CONTRADICTS = "--profile in-repo contradicts what was found: the tracking root is external"
CONTRADICTS_REMEDY = "Run without --profile to install the zero-footprint profile."
TRACKED_IN_REPO = "--profile zero-footprint contradicts what was found: this checkout tracks in-repo"
UNREADABLE_REGISTER = "cannot be read as a register"
NO_HARNESS_NAMED = "--harness names no harness: the harnesses are claude-code, codex"
LEVEL_PROJECT = "--level project places the skills in the repository"
SCHEMA_1_FOUND = "found because it holds a register"
A_LINK = "is a symbolic link: the install makes .tracking/ a folder of this checkout"
IN_NO_WORK_TREE = "is not inside a git work tree. Name a repository"
OUTSIDE_IN_REPO = ("--profile in-repo contradicts what was found: no repository here, so only the home folder can be "
                   "written. Run it in a repository")
NONE_ON_PATH ="no harness is recorded in a rules file, and neither `claude` nor `codex` is on PATH"
NO_TERMINAL = "no question can be put: stdin and stderr are not both a terminal. "
#: ``{project}``: the top, as a shell word — every command printed names the repository (D-1, check 4.1-5).
THE_COMMANDS = ("Run one of: `st-tracking install --repo-root {project} --dry-run --harness claude-code`, "
                "`st-tracking install --repo-root {project} --dry-run --harness codex` or "
                "`st-tracking install --repo-root {project} --dry-run --harness claude-code,codex`.")
READ_TWICE = "claude-code reads the session rules 2 times, in "
NOT_CHECKED_ON_BRANCHES = "an arc kept only on another branch is not checked"
#: The check's summaries (`next`), the project's top spelled ``<project>`` (`what_the_check_says`).
SAME_AND_HOLDS = "every placement is the same; the register's contract holds."
DIFFERS_AND_HOLDS = ("a placement differs or is missing; the register's contract holds. "
                     "`st-tracking install --repo-root <project> --harness claude-code,codex` puts them in place.")
SAME_AND_BROKEN = "every placement is the same; the register's contract does not hold."
DIFFERS_AND_NONE = ("a placement differs or is missing; no register to check. "
                    "`st-tracking install --repo-root <project> --harness claude-code,codex` puts them in place.")
FAILED = "Nothing was undone"
#: A schema-1 register: the v11 layout's.
SCHEMA_1 = "roles:\n  current-status:\n    file: .claude/session-context.md\n    write_mode: replace\n" \
           "    locator: {type: ref_block, key: current-status}\n"


# ---- the process's own home is watched, never cleaned -----------------------------------------------------------

_HOME = Path(os.path.expanduser("~"))
#: The folders the command writes into below a home folder (not `~/.claude` itself: Claude Code writes there) — a new
#: entry in one moves its mtime — and the one file it writes directly in `~/.claude`.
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
        """No terminal unless a test gives one: stdin is the null device."""
        kw.setdefault("stdin", subprocess.DEVNULL)
        kw.setdefault("cwd", self.project)
        return subprocess.run(list(argv), env=env or self.env, capture_output=True, encoding="utf-8", **kw)

    def git(self, folder: Path, *args: str) -> str:
        done = subprocess.run(["git", *args], cwd=folder, env=self.env, capture_output=True, encoding="utf-8")
        assert done.returncode == 0, f"git {' '.join(args)} failed: {done.stderr}"
        return done.stdout

    def answer(self, *argv: str, env: dict = None, **kw) -> dict:
        """The JSON a command printed, with its exit code as ``rc`` and its stderr as ``stderr``."""
        done = self.run(*argv, env=env, **kw)
        assert done.stdout.startswith("{"), f"no JSON (rc {done.returncode}): {done.stdout!r} {done.stderr!r}"
        return {**json.loads(done.stdout), "rc": done.returncode, "stderr": done.stderr}

    def skill(self, folder: str, name: str) -> Path:
        return self.home / folder / "skills" / name / "SKILL.md"


def given_a_project(tmp_path: Path, engine: Path) -> World:
    world = World(tmp_path, engine)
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


# ---- the vocabulary: builders -----------------------------------------------------------------------------------

def a_tracking_folder(world: World) -> None:
    """The starter under `.tracking/`, committed — a repository on `.tracking/`."""
    shutil.copytree(ASSETS / "starter", world.project / ".tracking")
    _write(world.project / ".tracking" / ".gitignore", IGNORE)
    world.git(world.project, "add", ".tracking")
    world.git(world.project, "commit", "-q", "-m", "tracking")


def a_store(world: World) -> None:
    """An external store `st-tracking init` makes, this clone pointed at it."""
    made = world.answer("st-tracking", "init", "--external", str(world.store))
    assert made["status"] == "created", made


def a_v11_register(world: World) -> None:
    _write(world.project / ".claude" / "handoff" / "registry.yaml", SCHEMA_1)


def a_register_that_cannot_be_read(world: World) -> None:
    _write(world.project / ".tracking" / "handoff" / "registry.yaml", "roles: [unclosed\n")


def session_context_alone(world: World) -> None:
    _write(world.project / ".claude" / "session-context.md", "# context\n")


def v11_files_and_no_register(world: World) -> None:
    _write(world.project / ".claude" / "session-log.md", "# Session log\n")


def a_tracking_folder_holding_a_file_of_its_own(world: World) -> None:
    _write(world.project / ".tracking" / "notes.md", "mine\n")


def a_schema_1_register_under_tracking(world: World) -> None:
    _write(world.project / ".tracking" / "handoff" / "registry.yaml", SCHEMA_1)


def a_tracking_link_to_a_folder_of_its_own(world: World) -> None:
    """`.tracking` a symbolic link to a folder outside the checkout that holds a file of the user's."""
    _write(world.base / "elsewhere" / "notes.md", "mine\n")
    (world.project / ".tracking").symlink_to(world.base / "elsewhere")


def a_folder_in_no_repository(world: World) -> Path:
    """`outside`, beside the project: a folder no git work tree holds."""
    folder = world.base / "outside"
    folder.mkdir()
    return folder


def a_claude_md(text) -> callable:
    """A builder: `CLAUDE.md` holding ``text`` (bytes or text)."""
    return lambda world: _write(world.project / "CLAUDE.md", text)


def a_dot_claude_md(text) -> callable:
    """A builder: `.claude/CLAUDE.md` holding ``text``."""
    return lambda world: _write(world.project / ".claude" / "CLAUDE.md", text)


def a_claude_md_importing_a_file_not_utf8(world: World) -> None:
    _write(world.project / "CLAUDE.md", "mine\n\n@notes.txt\n")
    _write(world.project / "notes.txt", b"caf\xe9\n")


def an_agents_folder_that_is_a_file(world: World) -> None:
    _write(world.home / ".agents", "a file\n")


def nothing(world: World) -> None:
    """The project as it is."""


def a_link_claude_md_to_agents_md(world: World) -> None:
    _write(world.project / "AGENTS.md", "agents\n")
    (world.project / "CLAUDE.md").symlink_to("AGENTS.md")


def rules_files(claude=None, agents=None) -> callable:
    """A builder: `CLAUDE.md` and `AGENTS.md` holding what is given, each left out when ``None``."""
    def build(world: World) -> None:
        for name, text in (("CLAUDE.md", claude), ("AGENTS.md", agents)):
            if text is not None:
                _write(world.project / name, text)
    return build


def an_arc(world: World, name: str = "alpha") -> None:
    """An arc's folder under `.tracking/arcs/`, its files as `st-arc start` derives them from the register."""
    register = load_register(world.project / ".tracking" / "handoff" / "registry.yaml", schemas=(2,))
    meta = ArcMeta(key="ZA", status="open", branch=name, created=date(2026, 1, 1))
    for path, text in scaffold_arc(register, name, meta).items():
        _write(world.project / ".tracking" / path, text)


def renamed(world: World, relative: str, old: str, new: str) -> None:
    """In the file ``relative`` below the project, ``old`` becomes ``new`` — it must be there."""
    path = world.project / relative
    text = path.read_bytes().decode("utf-8")
    assert old in text, f"{old!r} is not in {relative}"
    path.write_bytes(text.replace(old, new).encode("utf-8"))


# ---- the vocabulary: the verbs ----------------------------------------------------------------------------------

def when_installed(world: World, *flags: str, env: dict = None, **kw) -> dict:
    return world.answer("st-tracking", "install", *flags, env=env, **kw)


def when_asked_on_a_terminal(world: World, answer: str, *flags: str, env: dict) -> dict:
    """The install run with a pseudo-terminal as its stdin AND its stderr — where the question is put — ``answer``
    typed on it. Its JSON, with ``rc``; ``{}`` when it printed none or hung (the helper fails, never errors)."""
    main, child = pty.openpty()
    os.write(main, answer.encode("utf-8"))
    try:
        done = subprocess.run(["st-tracking", "install", *flags], env=env, cwd=world.project, stdin=child, stderr=child,
                              stdout=subprocess.PIPE, encoding="utf-8", timeout=60)
    except subprocess.TimeoutExpired:
        return {}
    finally:
        os.close(main)
        os.close(child)
    return {**json.loads(done.stdout), "rc": done.returncode} if done.stdout.startswith("{") else {}


def when_committed(world: World, *paths: str) -> None:
    world.git(world.project, "add", "--", *paths)
    world.git(world.project, "commit", "-q", "-m", "session tracking")


def when_the_command_next_prints_is_run(world: World, answer: dict, cwd: Path):
    """The `git -C … add …` that `next` prints, run as printed from ``cwd``; ``None`` when `next` prints none."""
    found = re.search(r"`(git -C [^`]*)`", answer.get("next", ""))
    return None if found is None else world.run(*shlex.split(found.group(1)), cwd=cwd)


def when_handed_off(world: World, payload: str) -> dict:
    """Staged, then promoted: the promote's answer (or the stage's, when it refused)."""
    path = world.base / "payloads" / "pending.md"
    _write(path, payload)
    staged = world.answer("st-handoff", "--payload", str(path))
    return world.answer("st-handoff", "--id", staged["handle"]) if staged.get("handle") else staged


def a_payload_filing_a_task() -> str:
    return ("---\nsession_title: Filed\n---\n## role: log-entry\n\n### summary\nFiled.\n\n### what_was_done\n- worked\n\n"
            "### next\n- go on\n\n## role: tasks-append\n- [ ] T-1 one task\n")


# ---- the vocabulary: what is there ------------------------------------------------------------------------------

def tree_of(root: Path, *, with_times: bool = False) -> dict:
    """Every entry under ``root``: a file's bytes (and its mtime), a link's target, a folder ``None`` — a git
    directory's own ``index`` left out (a read such as `git status` may rewrite it; what it holds is asked of git)."""
    def held(path: Path):
        if path.is_symlink():
            return os.readlink(path)
        if path.is_dir():
            return None
        return (path.read_bytes(), path.stat().st_mtime_ns) if with_times else path.read_bytes()
    def kept(path: Path) -> bool:
        return not (path.name == "index" and (path.parent / "HEAD").is_file())
    return {p.relative_to(root).as_posix(): held(p) for p in sorted(root.rglob("*")) if kept(p)} if root.exists() else {}


def the_world_as_it_is(world: World) -> dict:
    """Everything below the world's folder — project (its git folder included), home, `CODEX_HOME`, store, a linked
    folder's target, the remote — entry by entry; git's status and HEAD in the project."""
    status = world.git(world.project, "status", "--porcelain", "--untracked-files=all")
    return {"world": tree_of(world.base), "status": status, "head": world.git(world.project, "rev-parse", "HEAD")}


#: What an in-repo install with both harnesses places, below the world's folder: everything else must not move.
PLACED = ("proj/CLAUDE.md", "proj/AGENTS.md", "proj/.tracking", "home/.claude", "home/.agents", "codex-home")


def everything_the_install_does_not_place(world: World) -> dict:
    """The world's entries, but for those of ``PLACED`` and the folders above them."""
    held = tree_of(world.base)
    return {name: data for name, data in held.items()
            if not any(name == p or name.startswith(p + "/") or p.startswith(name + "/") for p in PLACED)}


def the_rules_files(world: World) -> dict:
    """`CLAUDE.md` and `AGENTS.md`: bytes, or ``("link", target)`` for a link, or ``None`` when absent."""
    def held(path: Path):
        if path.is_symlink():
            return ("link", os.readlink(path))
        return path.read_bytes() if path.exists() else None
    return {name: held(world.project / name) for name in ("CLAUDE.md", "AGENTS.md")}


def the_harnesses_named(answer: dict) -> list:
    """The harnesses an answer is about, each with why: ``[(name, why), …]``."""
    return [(h["name"], h["why"]) for h in answer.get("harnesses", [])]


def what_the_check_says(world: World, answer: dict) -> tuple:
    """The check family's one verdict: exit, status, the placements that are not the same (kind, path below the
    world, state), the roles that do not resolve (role, arc), the summary (`next`, the project's top as a shell word
    spelled ``<project>``), and whether it says that an arc kept only on another branch is not checked. It fails,
    never errors: a path outside the world is said as one."""
    def below(path: str) -> str:
        parts = Path(path).parts
        base = world.base.parts
        return "/".join(parts[len(base):]) if parts[:len(base)] == base else f"OUTSIDE THE WORLD: {path}"
    not_same = sorted((p["kind"], below(p["path"]), p["state"]) for p in answer.get("placements", [])
                      if p["state"] != "same")
    register = answer.get("register") or {}
    broken = sorted((r["role"], r["arc"]) for r in register.get("roles", []) if not r["resolves"])
    branches = any(NOT_CHECKED_ON_BRANCHES in sentence for sentence in register.get("sentences", []))
    said = answer.get("next")
    said = said.replace(shlex.quote(str(world.project)), "<project>") if said is not None else None
    return answer["rc"], answer["status"], not_same, broken, said, branches


def then_refused_and_the_world_as_it_was(world: World, answer: dict, rc: int, status: str, words: str,
                                         before: dict) -> None:
    """The refusals' one verdict: refused with ``rc`` and ``status``, in its own ``words``; everything below the
    world's folder, git's status and HEAD as they were."""
    assert (answer["rc"], answer["status"]) == (rc, status), answer
    assert words in answer["reason"], answer["reason"]
    assert the_world_as_it_is(world) == before


def then_the_starter_is_in_tracking(world: World) -> None:
    """`.tracking/` holds the starter's files with the package's bytes, and the `.gitignore`."""
    tracking = world.project / ".tracking"
    files = {p.relative_to(tracking).as_posix(): p.read_bytes() for p in tracking.rglob("*") if p.is_file()}
    expected = {name: (ASSETS / "starter" / name).read_bytes() for name in STARTER if name != ".gitignore"}
    assert files == {**expected, ".gitignore": IGNORE}


# ==== a new repository, end to end (a story) =========================================================================

def test_a_new_repository_gets_tracking_rules_and_skills_and_resumes_and_hands_off_once_committed(tmp_path, st_engine):
    """install, the `git add` `next` prints — run as printed, from another folder — a commit, `st-resume`, a handoff."""
    world = given_a_project(tmp_path, st_engine)

    answer = when_installed(world, "--harness", BOTH)

    assert answer["status"] == "installed", answer
    then_the_starter_is_in_tracking(world)
    assert the_rules_files(world) == {"CLAUDE.md": b"@AGENTS.md\n", "AGENTS.md": f"{BLOCK}\n".encode()}

    added = when_the_command_next_prints_is_run(world, answer, cwd=world.base)
    world.git(world.project, "commit", "-q", "-m", "session tracking")
    resumed = world.run("st-resume")

    assert (added is not None and added.returncode, world.git(world.project, "status", "--porcelain",
                                                              "--untracked-files=all")) == (0, ""), answer["next"]

    assert (resumed.returncode, "== Status (shared) ==" in resumed.stdout) == (0, True), resumed

    handed = when_handed_off(world, a_payload_filing_a_task())

    assert handed["status"] == "committed", handed
    assert "- [ ] T-1 one task" in (world.project / ".tracking" / "tasks.md").read_bytes().decode("utf-8")


# ==== the second run (a story) ======================================================================================

def test_a_second_run_changes_no_byte_and_no_mtime(tmp_path, st_engine):
    """Every file the install owns, in the project and at home, is untouched by the second run."""
    world = given_a_project(tmp_path, st_engine)
    first = when_installed(world, "--harness", BOTH)
    assert first["status"] == "installed", first
    before = (tree_of(world.project, with_times=True), tree_of(world.home, with_times=True))

    second = when_installed(world, "--harness", BOTH)

    assert {p["action"] for p in second["placements"]} == {"unchanged"}, second
    assert (tree_of(world.project, with_times=True), tree_of(world.home, with_times=True)) == before


# ==== zero-footprint and a repository on .tracking/ (stories) =======================================================

def test_zero_footprint_writes_nothing_in_the_repository_or_its_git_folder(tmp_path, st_engine):
    """A clone that points at a store: the rules at home (`CODEX_HOME`'s AGENTS.md), the skills at home."""
    world = given_a_project(tmp_path, st_engine)
    a_store(world)
    before = tree_of(world.project)

    answer = when_installed(world, "--harness", BOTH)

    assert (answer["profile"]["name"], answer["status"]) == ("zero-footprint", "installed"), answer
    assert tree_of(world.project) == before
    assert [path.read_bytes() for path in (world.codex_home / "AGENTS.md", world.home / ".claude" / "CLAUDE.md")] == \
        [f"{BLOCK}\n".encode()] * 2


def test_a_repository_on_tracking_gets_no_tracking_file(tmp_path, st_engine):
    """Its `.tracking/` stays as committed; no `.claude/` appears."""
    world = given_a_project(tmp_path, st_engine)
    a_tracking_folder(world)
    before = tree_of(world.project / ".tracking")

    answer = when_installed(world, "--harness", BOTH)

    assert answer["status"] == "installed", answer
    assert {p["kind"] for p in answer["placements"]} == {"rules", "skill"}, answer
    assert tree_of(world.project / ".tracking") == before
    assert not (world.project / ".claude").exists()


# ==== outside any repository (one-offs: the folder is not the project the vocabulary's world runs in) ================

def test_outside_any_repository_only_the_home_folder_is_written(tmp_path, st_engine):
    """No profile named: zero-footprint, found; the folder it ran in stays empty."""
    world = given_a_project(tmp_path, st_engine)
    outside = a_folder_in_no_repository(world)

    answer = when_installed(world, "--harness", BOTH, cwd=outside)

    assert (answer["status"], answer["profile"]["name"], answer["profile"]["why"]) == (
        "installed", "zero-footprint", "found"), answer
    assert tree_of(outside) == {}
    assert (world.codex_home / "AGENTS.md").read_bytes() == f"{BLOCK}\n".encode()


def test_outside_any_repository_the_in_repo_profile_is_refused(tmp_path, st_engine):
    """`--profile in-repo` where there is no repository: refused, nothing written at home."""
    world = given_a_project(tmp_path, st_engine)
    outside = a_folder_in_no_repository(world)
    before_home = tree_of(world.home)

    answer = when_installed(world, "--harness", BOTH, "--profile", "in-repo", cwd=outside)

    assert (answer["rc"], answer["status"]) == (1, "profile_error"), answer
    assert OUTSIDE_IN_REPO in answer["reason"], answer
    assert tree_of(world.home) == before_home
    assert not world.codex_home.exists()


# ==== an interrupted creation (a story) =============================================================================

def test_a_creation_stopped_before_its_register_leaves_the_checkout_as_it_was_and_the_same_command_completes_it(
        tmp_path, st_engine):
    """`.tracking/handoff/` cannot be written into: the run fails at the register, the last step."""
    world = given_a_project(tmp_path, st_engine)
    (world.project / ".tracking" / "handoff").mkdir(parents=True)
    (world.project / ".tracking" / "handoff").chmod(0o555)
    register = world.project / ".tracking" / "handoff" / "registry.yaml"
    resumed_before = world.run("st-resume")

    answer = when_installed(world, "--harness", BOTH)
    resumed_after = world.run("st-resume")

    assert (answer["rc"], answer["status"]) == (1, "failed"), answer
    assert (FAILED in answer["reason"], f"Written: {world.project / 'CLAUDE.md'}, " in answer["reason"],
            answer["reason"].endswith(f"not written: {register}. Run the same command again to complete it once the "
                                      f"cause is fixed.")) == (True, True, True), answer["reason"]
    assert (os.path.lexists(register), [(r.returncode, r.stdout, r.stderr) for r in (resumed_after,)]) == (
        False, [(resumed_before.returncode, resumed_before.stdout, resumed_before.stderr)])

    (world.project / ".tracking" / "handoff").chmod(0o755)
    again = when_installed(world, "--harness", BOTH)

    assert again["status"] == "installed", again
    written = sorted((p["kind"], p["action"]) for p in again["placements"] if p["action"] != "unchanged")
    assert written == [("register", "create")], written
    then_the_starter_is_in_tracking(world)


# ==== the skills (a story) ==========================================================================================

def test_a_skill_replaced_twice_keeps_both_earlier_copies(tmp_path, st_engine):
    """`.bak`, then `.bak-2`: an earlier backup is never overwritten."""
    world = given_a_project(tmp_path, st_engine)
    skill = world.skill(".claude", "session-resume")

    when_installed(world, "--harness", "claude-code")
    _write(skill, b"first edit\n")
    when_installed(world, "--harness", "claude-code")
    _write(skill, b"second edit\n")
    when_installed(world, "--harness", "claude-code")

    assert [skill.read_bytes(), skill.with_name(skill.name + ".bak").read_bytes(),
            skill.with_name(skill.name + ".bak-2").read_bytes()] == [
        (ASSETS / "skills" / "session-resume" / "SKILL.md").read_bytes(), b"first edit\n", b"second edit\n"]


# ==== each refusal (a state → verdict family) =======================================================================

REFUSALS = [
    pytest.param(a_v11_register, ["--harness", BOTH], 1, "layout_error", V11, id="v11-register"),
    pytest.param(v11_files_and_no_register, ["--harness", BOTH], 1, "layout_error", V11_FILES, id="v11-files"),
    pytest.param(a_tracking_folder_holding_a_file_of_its_own, ["--harness", BOTH], 1, "layout_error", FOREIGN,
                 id="a-foreign-tracking-folder"),
    pytest.param(a_schema_1_register_under_tracking, ["--harness", BOTH], 1, "layout_error", SCHEMA_1_FOUND,
                 id="schema-1-under-tracking"),
    pytest.param(a_claude_md(b"caf\xe9\n"), ["--harness", BOTH], 1, "rules_error", NOT_UTF8, id="not-utf8"),
    pytest.param(a_claude_md(f"x\n{OPENING}\ny\n"), ["--harness", BOTH], 1, "rules_error", OPENING_ALONE,
                 id="an-opening-marker-alone"),
    pytest.param(a_claude_md(f"{V11_BLOCK}\n{BLOCK}\n"), ["--harness", BOTH], 1, "rules_error", TWO_BLOCKS,
                 id="two-blocks"),
    pytest.param(a_claude_md(f"mine\n{V11_BLOCK.replace('v11', 'v13')}\n"), ["--harness", BOTH], 1, "rules_error",
                 LATER_VERSION, id="a-later-version-is-never-downgraded"),
    pytest.param(a_claude_md(f"```\n{V11_BLOCK}\n```\n"), ["--check", "--harness", BOTH], 1, "rules_error",
                 IN_CODE, id="a-fenced-example-is-no-block"),
    pytest.param(an_agents_folder_that_is_a_file, ["--harness", BOTH], 1, "folder_error", NOT_A_FOLDER,
                 id="a-file-where-a-folder-goes"),
    pytest.param(a_tracking_link_to_a_folder_of_its_own, ["--harness", BOTH], 1, "layout_error", A_LINK,
                 id="a-tracking-link"),
    pytest.param(nothing, ["--harness", BOTH, "--repo-root", "no-such-folder"], 2, "error", IN_NO_WORK_TREE,
                 id="a-repo-root-that-is-not-there"),
    pytest.param(nothing, ["--harness", "cursor"], 2, "error", UNKNOWN, id="an-unknown-harness"),
    pytest.param(a_store, ["--harness", BOTH, "--profile", "in-repo"], 1, "profile_error", CONTRADICTS,
                 id="a-profile-contradicting-the-store"),
    pytest.param(a_store, ["--harness", BOTH, "--level", "project"], 2, "error", LEVEL_PROJECT,
                 id="level-project-under-zero-footprint"),
    pytest.param(a_store, ["--harness", BOTH, "--profile", "in-repo"], 1, "profile_error", CONTRADICTS_REMEDY,
                 id="a-contradicted-profile-says-to-run-without-it"),
    pytest.param(a_register_that_cannot_be_read, ["--harness", BOTH], 1, "layout_error", UNREADABLE_REGISTER,
                 id="a-register-that-cannot-be-read"),
    pytest.param(session_context_alone, ["--harness", BOTH, "--dry-run"], 1, "layout_error", V11_FILES,
                 id="v11-session-context-alone"),
    pytest.param(a_tracking_folder, ["--harness", BOTH, "--profile", "zero-footprint"], 1, "profile_error",
                 TRACKED_IN_REPO, id="zero-footprint-in-a-tracked-repository"),
    pytest.param(nothing, ["--harness", ""], 2, "error", NO_HARNESS_NAMED, id="an-empty-harness-list"),
    pytest.param(nothing, ["--harness", "codex,cursor"], 2, "error", UNKNOWN, id="one-unknown-harness-among-known"),
]


@pytest.mark.parametrize("build, flags, rc, status, words", REFUSALS)
def test_each_refusal_is_said_in_its_own_words_and_changes_nothing(tmp_path, st_engine, build, flags, rc, status,
                                                                    words):
    """Refused before anything changes."""
    world = given_a_project(tmp_path, st_engine)
    build(world)
    before = the_world_as_it_is(world)

    answer = when_installed(world, *flags)

    then_refused_and_the_world_as_it_was(world, answer, rc, status, words, before)


# ==== the harnesses (state → verdict families) ======================================================================

HARNESS_CHOICES = [
    pytest.param(a_claude_md(f"mine\n\n{V11_BLOCK}\n"), NO_STUBS, None, [("claude-code", "recorded")],
                 id="recorded"),
    pytest.param(rules_files(claude="@AGENTS.md\n", agents=f"{V11_BLOCK}\n"), NO_STUBS, None,
                 [("claude-code", "recorded"), ("codex", "recorded")], id="recorded-by-import"),
    pytest.param(rules_files(claude="`see @AGENTS.md`\n", agents=f"{V11_BLOCK}\n"), NO_STUBS, None,
                 [("codex", "recorded")], id="an-import-in-a-code-span-records-nothing"),
    pytest.param(rules_files(claude=f"{V11_BLOCK}\n", agents="@CLAUDE.md\n"), NO_STUBS, None,
                 [("claude-code", "recorded")], id="what-agents-md-imports-records-nothing"),
    pytest.param(a_dot_claude_md(f"mine\n{V11_BLOCK}\n"), NO_STUBS, None, [("claude-code", "recorded")],
                 id="recorded-in-dot-claude"),
    pytest.param(a_claude_md_importing_a_file_not_utf8, ("claude",), None, [("claude-code", "found")],
                 id="an-imported-file-not-utf8-stops-nothing"),
    pytest.param(nothing, ("codex",), None, [("codex", "found")], id="found"),
    pytest.param(nothing, ("claude", "codex"), "codex\n", [("codex", "asked")], id="asked"),
    pytest.param(nothing, ("claude", "codex"), "all\n", [("claude-code", "asked"), ("codex", "asked")], id="asked-all"),
]


@pytest.mark.parametrize("build, programs, typed, expected", HARNESS_CHOICES)
def test_with_no_harness_named_the_harnesses_are_recorded_found_or_asked(tmp_path, st_engine, build, programs, typed,
                                                                         expected):
    """A dry run: which harnesses the answer is about, and why."""
    world = given_a_project(tmp_path, st_engine)
    build(world)
    env = a_path_with(world, *programs)

    if typed is None:
        answer = when_installed(world, "--dry-run", env=env)
    else:
        answer = when_asked_on_a_terminal(world, typed, "--dry-run", env=env)

    assert (answer["status"], the_harnesses_named(answer)) == ("dry_run", expected), answer


NO_CHOICE = [
    pytest.param(("claude", "codex"), NO_TERMINAL + THE_COMMANDS, id="several-and-no-terminal"),
    pytest.param(NO_STUBS, NONE_ON_PATH, id="none-on-path"),
]


@pytest.mark.parametrize("programs, words", NO_CHOICE)
def test_with_no_harness_to_take_the_install_is_refused_with_the_commands_to_choose_from(tmp_path, st_engine,
                                                                                          programs, words):
    """Exit 2; the world as it was."""
    world = given_a_project(tmp_path, st_engine)
    env = a_path_with(world, *programs)
    before = the_world_as_it_is(world)

    answer = when_installed(world, "--dry-run", env=env)

    then_refused_and_the_world_as_it_was(world, answer, 2, "no_harness", words.format(
        project=shlex.quote(str(world.project))), before)
    assert answer["stderr"] == "", answer["stderr"]


# ==== the rules block (a state → verdict family) ====================================================================

RULES_EDITS = [
    pytest.param(rules_files(claude=f"top\n{V11_BLOCK}\nbottom\n"),
                 {"CLAUDE.md": f"top\n{BLOCK}\nbottom\n".encode(), "AGENTS.md": f"{BLOCK}\n".encode()},
                 id="v11-replaced-where-it-stands"),
    pytest.param(rules_files(claude="mine\n", agents="theirs"),
                 {"CLAUDE.md": f"mine\n\n{BLOCK}\n".encode(), "AGENTS.md": f"theirs\n\n{BLOCK}\n".encode()},
                 id="added-at-the-end"),
    pytest.param(rules_files(claude="a\r\nb\r\n"),
                 {"CLAUDE.md": b"a\r\nb\r\n\r\n" + BLOCK.replace("\n", "\r\n").encode() + b"\r\n",
                  "AGENTS.md": f"{BLOCK}\n".encode()}, id="crlf-kept"),
    pytest.param(a_link_claude_md_to_agents_md,
                 {"CLAUDE.md": ("link", "AGENTS.md"), "AGENTS.md": f"agents\n\n{BLOCK}\n".encode()},
                 id="through-a-link-the-link-stays"),
    pytest.param(rules_files(claude="@AGENTS.md\n"),
                 {"CLAUDE.md": b"@AGENTS.md\n", "AGENTS.md": f"{BLOCK}\n".encode()}, id="claude-md-imports-agents-md"),
    pytest.param(rules_files(claude="mine\n", agents="@CLAUDE.md\n"),
                 {"CLAUDE.md": f"mine\n\n{BLOCK}\n".encode(), "AGENTS.md": f"@CLAUDE.md\n\n{BLOCK}\n".encode()},
                 id="the-guard-is-claude-codes-alone"),
]


@pytest.mark.parametrize("build, expected", RULES_EDITS)
def test_the_rules_block_lands_in_each_rules_file_and_nothing_else_moves(tmp_path, st_engine, build, expected):
    """The rules files before → their bytes after, both harnesses named."""
    world = given_a_project(tmp_path, st_engine)
    build(world)
    before = everything_the_install_does_not_place(world)

    answer = when_installed(world, "--harness", BOTH)

    assert answer["status"] == "installed", answer
    assert the_rules_files(world) == expected
    assert everything_the_install_does_not_place(world) == before


def test_a_claude_md_that_imports_agents_md_and_holds_a_block_of_its_own_gets_todays_and_both_are_named(tmp_path,
                                                                                                         st_engine):
    """R2 over the ARC-D15 guard's second half: no file Claude Code reads keeps an OLD block — its own is replaced
    where it stands — and the warning names both files it reads the rules in; neither is removed."""
    world = given_a_project(tmp_path, st_engine)
    rules_files(claude=f"@AGENTS.md\n\n{V11_BLOCK}\n")(world)

    answer = when_installed(world, "--harness", BOTH)

    assert the_rules_files(world) == {"CLAUDE.md": f"@AGENTS.md\n\n{BLOCK}\n".encode(), "AGENTS.md": f"{BLOCK}\n".encode()}
    assert (len(answer["warnings"]), READ_TWICE in answer["warnings"][0], str(world.project / "CLAUDE.md") in
            answer["warnings"][0], str(world.project / "AGENTS.md") in answer["warnings"][0]) == (1, True, True, True), \
        answer


# ==== --check (a state → verdict family) ============================================================================

def installed_in_a_new_repository(world: World) -> None:
    done = when_installed(world, "--harness", BOTH)
    assert done["status"] == "installed", done


def and_a_skill_edited(world: World) -> None:
    installed_in_a_new_repository(world)
    _write(world.skill(".claude", "session-resume"), "edited\n")


def and_a_skill_in_crlf(world: World) -> None:
    installed_in_a_new_repository(world)
    path = world.skill(".agents", "session-resume")
    path.write_bytes(path.read_bytes().replace(b"\n", b"\r\n"))


def and_the_block_edited(world: World) -> None:
    """One word changed in the MIDDLE of the installed block, taken from the rules text and standing once in the block
    (so in no marker): a check that compares the block's first lines alone, or its last ones, is caught."""
    installed_in_a_new_repository(world)
    words = [word for word in RULES_TEXT.split() if word.isalpha() and BLOCK.count(word) == 1]
    assert words, "the rules text holds no word that stands once in its block"
    word, lines = words[len(words) // 2], RULES_TEXT.strip().splitlines()
    assert word not in f"{lines[0]}\n{lines[-1]}", f"no line between the rules text's first and last holds {word!r}"
    renamed(world, "AGENTS.md", word, f"{word}-edited")


def and_a_shared_block_renamed_away(world: World) -> None:
    installed_in_a_new_repository(world)
    renamed(world, ".tracking/context.md", "ref:user-prefs ", "ref:preferences ")


def and_an_arc(world: World) -> None:
    installed_in_a_new_repository(world)
    an_arc(world)


def and_an_arc_whose_block_is_renamed_away(world: World) -> None:
    and_an_arc(world)
    renamed(world, ".tracking/arcs/alpha/context.md", "arc:status ", "arc:state ")


def and_claude_md_importing_agents_md(world: World) -> None:
    """`CLAUDE.md` holds only `@AGENTS.md`, then both harnesses installed (the ARC-D15 guard)."""
    rules_files(claude="@AGENTS.md\n")(world)
    installed_in_a_new_repository(world)


def a_store_installed(world: World) -> None:
    a_store(world)
    done = when_installed(world, "--harness", BOTH)
    assert done["status"] == "installed", done


def and_the_store_moved_away(world: World) -> None:
    a_store_installed(world)
    world.store.rename(world.base / "store-moved")


SKILL_FILES = [("skill", f"home/{folder}/skills/{name}/SKILL.md", "missing")
               for folder in (".claude", ".agents") for name in SKILLS]
NEW_TRACKING = [(kind, f"proj/.tracking/{name}", "missing") for kind, name in (
    ("ignore", ".gitignore"), ("register", "handoff/registry.yaml"), ("starter", "context.md"),
    ("starter", "resume.yaml"), ("starter", "tasks.md"))]
CHECKS = [
    pytest.param(nothing, (1, "differs", sorted([("rules", "proj/AGENTS.md", "missing"),
                                                 ("rules", "proj/CLAUDE.md", "missing"), *SKILL_FILES, *NEW_TRACKING]),
                           [], DIFFERS_AND_NONE, False), id="nothing-installed"),
    pytest.param(installed_in_a_new_repository, (0, "checked", [], [], SAME_AND_HOLDS, True), id="installed"),
    pytest.param(and_a_skill_edited, (1, "differs", [("skill", "home/.claude/skills/session-resume/SKILL.md",
                                                      "differs")], [], DIFFERS_AND_HOLDS, True), id="a-skill-edited"),
    pytest.param(and_a_skill_in_crlf, (0, "checked", [], [], SAME_AND_HOLDS, True), id="line-ends-aside"),
    pytest.param(and_the_block_edited, (1, "differs", [("rules", "proj/AGENTS.md", "differs")], [], DIFFERS_AND_HOLDS,
                                        True), id="the-block-by-its-whole-text"),
    pytest.param(and_a_shared_block_renamed_away, (1, "differs", [], [("user-prefs", None)], SAME_AND_BROKEN, True),
                 id="a-shared-block-renamed-away"),
    pytest.param(and_an_arc, (0, "checked", [], [], SAME_AND_HOLDS, True), id="an-arc-control"),
    pytest.param(and_an_arc_whose_block_is_renamed_away, (1, "differs", [], [("arc-status", "alpha")], SAME_AND_BROKEN,
                                                          True), id="an-arc-block-renamed-away"),
    pytest.param(a_store_installed, (0, "checked", [], [], SAME_AND_HOLDS, True), id="a-store"),
    pytest.param(and_the_store_moved_away, (1, "differs", [], [], SAME_AND_BROKEN, False), id="a-store-moved-away"),
    pytest.param(and_claude_md_importing_agents_md, (0, "checked", [], [], SAME_AND_HOLDS, True),
                 id="a-claude-md-that-imports-agents-md"),
]


@pytest.mark.parametrize("build, expected", CHECKS)
def test_the_check_answers_each_state_and_the_registers_contract(tmp_path, st_engine, build, expected):
    """Exit 0 only when every placement is the same and the contract holds."""
    world = given_a_project(tmp_path, st_engine)
    build(world)

    answer = when_installed(world, "--check", "--harness", BOTH)

    assert what_the_check_says(world, answer) == expected, answer


def test_a_store_that_cannot_be_used_is_said_in_the_store_checks_own_sentence(tmp_path, st_engine):
    """The check names the folder and says why — nothing else of the register is asked."""
    world = given_a_project(tmp_path, st_engine)
    and_the_store_moved_away(world)

    answer = when_installed(world, "--check", "--harness", BOTH)

    assert (answer["rc"], answer["status"]) == (1, "differs"), answer
    register = answer["register"]
    assert (register["roles"], len(register["sentences"]), "git config sessiontracking.root" in register["sentences"][0],
            str(world.store) in register["sentences"][0]) == ([], 1, True, True), answer


# ==== --dry-run (a structural one-off) ==============================================================================

def test_a_dry_run_answers_what_an_install_would_do_and_writes_nothing(tmp_path, st_engine):
    """A new repository whose `CLAUDE.md` holds a v11 block and whose `AGENTS.md` holds none: each action named
    as an install would take it, the world as it was."""
    world = given_a_project(tmp_path, st_engine)
    rules_files(claude=f"{V11_BLOCK}\n", agents="theirs\n")(world)
    before = the_world_as_it_is(world)

    answer = when_installed(world, "--dry-run", "--harness", BOTH)

    actions = [p["action"] for p in answer.get("placements", [])]
    assert (answer["status"], actions[:2], set(actions[2:])) == ("dry_run", ["replace_block", "add_block"], {"create"}), \
        answer
    assert the_world_as_it_is(world) == before


# ==== the stories review 4.1-2 B found missing, and its NONE rows where a user meets the drift ==========================

def test_level_project_places_the_skills_in_the_repository_and_the_next_command_commits_them(tmp_path, st_engine):
    """In-repo, `--level project`, end to end: install, the printed `git add`, a commit, the check, `st-resume`."""
    world = given_a_project(tmp_path, st_engine)

    answer = when_installed(world, "--harness", BOTH, "--level", "project")
    added = when_the_command_next_prints_is_run(world, answer, cwd=world.base)
    world.git(world.project, "commit", "-q", "-m", "tracking")
    checked = when_installed(world, "--check", "--harness", BOTH, "--level", "project")
    resumed = world.run("st-resume")

    skills_here = all((world.project / folder / "skills" / name / "SKILL.md").is_file()
                      for folder in (".claude", ".agents") for name in SKILLS)
    assert (answer["status"], added is not None and added.returncode,
            world.git(world.project, "status", "--porcelain", "--untracked-files=all"), skills_here,
            (checked["rc"], checked["status"]), resumed.returncode) == ("installed", 0, "", True, (0, "checked"), 0), \
        answer


def test_a_check_with_no_harness_named_checks_the_harnesses_recorded(tmp_path, st_engine):
    """`--check` alone, no program on PATH: the rules files record both harnesses; all is the same."""
    world = given_a_project(tmp_path, st_engine)
    installed_in_a_new_repository(world)

    answer = when_installed(world, "--check", env=a_path_with(world))

    assert (answer["rc"], answer["status"], the_harnesses_named(answer)) == (
        0, "checked", [("claude-code", "recorded"), ("codex", "recorded")]), answer


#: The folder the world lies in (below ``tmp_path``), the flags given, where the command runs (`proj`, or `outside`
#: any repository), and a command offered — ``{project}`` the top as a shell word. D-1 (check 4.1-5): a command
#: offered names the repository the run found; a `--repo-root` given is kept as given; outside any repository, none.
OFFERED = [
    pytest.param("", ("--dry-run", "--repo-root", "{project}"), "proj", "st-tracking install --repo-root {project} "
                 "--dry-run --harness codex", id="keeps-the-repo-root"),
    pytest.param("", ("--profile", "in-repo", "--dry-run"), "proj",
                 "st-tracking install --repo-root {project} --profile in-repo --dry-run --harness codex",
                 id="keeps-the-profile"),
    pytest.param("", ("--dry-run",), "proj", "st-tracking install --repo-root {project} --dry-run --harness codex",
                 id="D-1-names-the-top-it-found"),
    pytest.param("", ("--dry-run", "--repo-root", "."), "proj", "st-tracking install --repo-root . --dry-run --harness "
                 "codex", id="D-1-keeps-a-repo-root-as-given"),
    pytest.param("a b", ("--dry-run",), "proj", "st-tracking install --repo-root {project} --dry-run --harness codex",
                 id="D-1-quotes-the-top"),
    pytest.param("", ("--dry-run",), "outside", "st-tracking install --dry-run --harness codex",
                 id="D-1-names-none-outside-any-repository"),
]


@pytest.mark.parametrize("folder, flags, where, offered", OFFERED)
def test_the_commands_offered_repeat_the_command_as_given(tmp_path, st_engine, folder, flags, where, offered):
    """Run from ``where``, two harnesses on PATH, no terminal: each command offered is the one given, naming the
    repository."""
    (tmp_path / folder).mkdir(exist_ok=True)
    world = given_a_project(tmp_path / folder, st_engine)
    (world.base / "outside").mkdir()
    given = [flag.format(project=world.project) for flag in flags]

    answer = when_installed(world, *given, env=a_path_with(world, "claude", "codex"), cwd=world.base / where)

    assert offered.format(project=shlex.quote(str(world.project))) in answer.get("reason", ""), answer


def test_a_claude_md_that_imports_agents_md_and_holds_no_block_is_not_warned_of(tmp_path, st_engine):
    """The ARC-D15 guard's control: nothing is read twice, so nothing is said."""
    world = given_a_project(tmp_path, st_engine)
    rules_files(claude="mine\n\n@AGENTS.md\n")(world)

    answer = when_installed(world, "--harness", BOTH)

    assert (answer["status"], answer["warnings"]) == ("installed", []), answer


def test_claude_code_alone_adds_no_block_to_a_claude_md_whose_import_holds_one(tmp_path, st_engine):
    """Codex installed first; `CLAUDE.md` then imports `AGENTS.md`; Claude Code alone leaves it."""
    world = given_a_project(tmp_path, st_engine)
    when_installed(world, "--harness", "codex")
    _write(world.project / "CLAUDE.md", "@AGENTS.md\n")

    answer = when_installed(world, "--harness", "claude-code")

    assert (answer["status"], (world.project / "CLAUDE.md").read_bytes()) == ("installed", b"@AGENTS.md\n"), answer


def test_a_claude_md_that_is_a_folder_is_refused_as_one_when_no_harness_is_named(tmp_path, st_engine):
    """The harnesses recorded read every rules file: a folder there is a `folder_error`, not a crash."""
    world = given_a_project(tmp_path, st_engine)
    (world.project / "CLAUDE.md").mkdir()

    answer = when_installed(world, "--dry-run", env=a_path_with(world, "claude"))

    assert (answer["rc"], answer["status"]) == (1, "folder_error"), answer


def test_a_codex_home_of_white_space_is_not_set(tmp_path, st_engine):
    """Outside any repository: Codex's rules go to `~/.codex/AGENTS.md`, nothing into the folder it ran in."""
    world = given_a_project(tmp_path, st_engine)
    outside = a_folder_in_no_repository(world)

    when_installed(world, "--harness", "codex", env=dict(world.env, CODEX_HOME="   "), cwd=outside)

    assert (tree_of(outside), (world.home / ".codex" / "AGENTS.md").exists()) == ({}, True)


def test_a_role_file_that_is_not_utf8_is_a_role_that_does_not_resolve(tmp_path, st_engine):
    """The check answers `differs`, not a crash."""
    world = given_a_project(tmp_path, st_engine)
    installed_in_a_new_repository(world)
    (world.project / ".tracking" / "context.md").write_bytes(b"\xff\xfe\n")

    answer = when_installed(world, "--check", "--harness", BOTH)

    assert (answer["rc"], answer["status"]) == (1, "differs"), answer


def test_a_dangling_backup_link_is_skipped_for_the_next_free_name(tmp_path, st_engine):
    """`SKILL.md.bak` a link to nothing: the backup is `.bak-2`."""
    world = given_a_project(tmp_path, st_engine)
    when_installed(world, "--harness", "claude-code")
    skill = world.skill(".claude", "session-resume")
    _write(skill, b"edited\n")
    skill.with_name("SKILL.md.bak").symlink_to(world.base / "nowhere")

    answer = when_installed(world, "--harness", "claude-code")

    assert (answer["status"], skill.with_name("SKILL.md.bak-2").read_bytes()) == ("installed", b"edited\n"), answer


def test_a_claude_folder_of_settings_alone_is_no_v11_layout(tmp_path, st_engine):
    """The v11-files refusal's control: `.claude/settings.json` is no tracking file."""
    world = given_a_project(tmp_path, st_engine)
    _write(world.project / ".claude" / "settings.json", "{}\n")

    answer = when_installed(world, "--harness", BOTH)

    assert answer["status"] == "installed", answer
