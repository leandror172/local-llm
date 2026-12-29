"""A project that is not tracked: every command that reads tracking says so in ONE sentence (session-arcs step 4.2;
AB-D37 (5), T-227 (f)) — and a project that is tracked answers as before.

**Written in the executable-spec style (`docs/patterns/test-authoring-executable-spec.md`), triaged per test:**

- what a reading command says where nothing is tracked — a state → verdict family: three states (a bare project; one
  holding `.claude/settings.json` alone; one with an empty `.tracking/`) × every reading command, ONE verdict
  (`then_it_said_the_project_is_not_tracked`, then `then_the_project_is_as_it_was`), parametrized;
- the controls, where the guard must NOT fire — a family: a v11 project, a schema-2 project, a setting naming a store
  that cannot be used, a register named with `--registry`; ONE verdict (`then_it_answered_as_a_tracked_project`);
- each remedy the sentence prints, run as printed — a story (`given_ / when_ / then_`);
- a resume.yaml that names a register elsewhere, in a project with none where the lookup looks — a structural one-off
  that pins the reading of "not tracked" (Claude's, said in the report).

Every command runs through the real launchers (`conftest.st_engine`) with HOME and CODEX_HOME inside `tmp_path`; nothing
here imports the package's code. Every world is built in the test's body; a helper FAILS, it never ERRORS; the
vocabulary lives here (the mutation tool copies one test file plus conftest.py).
"""

import hashlib
import json
import os
import re
import shlex
import shutil
import subprocess
from pathlib import Path

import pytest

import sessiontracking

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="git not available")

# ---- the vocabulary: constants -------------------------------------------------------------------------------------

THE_STARTER = Path(sessiontracking.__file__).resolve().parent / "assets" / "starter"
STARTER = ["handoff/registry.yaml", "resume.yaml", "context.md", "tasks.md"]
ALPHA, ZA = "alpha", "ZA"
BARE, SETTINGS_ONLY, EMPTY_TRACKING = "bare", "settings-only", "empty-tracking"
NOT_TRACKED_STATES = [BARE, SETTINGS_ONLY, EMPTY_TRACKING]
V11, SCHEMA_2, UNUSABLE_STORE, NAMED_REGISTER = "v11", "schema-2", "unusable-store", "named-register"
#: A v11 project whose `.claude/handoff/` cannot be searched; a project whose `.tracking/` cannot be opened.
UNREADABLE_REGISTER, UNREADABLE_TRACKING = "unreadable-register", "unreadable-tracking"
#: A project with no register whose `git config sessiontracking.root` is a relative path (which no root can be).
RELATIVE_SETTING = "relative-setting"
#: The payload a stage is given, outside the project.
PAYLOAD = "payload.md"

#: The one sentence, for the project it names.
NOT_TRACKED = ("{project} is not tracked: it holds no register (.tracking/handoff/registry.yaml or "
               ".claude/handoff/registry.yaml) and no setting names a tracking root for it ($SESSION_TRACKING_ROOT, "
               "git config sessiontracking.root) — if this is an old branch of a project that is already tracked, "
               "merge the newer branch into it; to start tracking it, run "
               "`st-tracking install` in it (with more than one "
               "harness installed, it names them to choose from), or `st-tracking init --external` followed by a "
               "folder you choose, to keep the tracking files of this clone — every work tree of it — in that folder.")
#: The words of the sentence that no tracked project's answer holds.
IS_NOT_TRACKED = "is not tracked: it holds no register"
#: A command the sentence prints: a backticked span that opens with `st-tracking`.
REMEDY = re.compile(r"`(st-tracking [^`]+)`")

#: Every command that reads tracking: its argv, and whether it answers in JSON (`st-handoff`, `st-arc`) or on stderr.
READING_COMMANDS = {
    "summary": (("st-resume",), False),
    "arc-summary": (("st-resume", ALPHA), False),
    "region": (("st-resume", "--region", "current-status"), False),
    "out": (("st-resume", "--out"), False),
    "draft": (("st-handoff", "--draft"), True),
    "stage": (("st-handoff", "--payload", PAYLOAD), True),
    "promote": (("st-handoff", "--id", "a-handle"), True),
    "abort": (("st-handoff", "--abort", "a-handle"), True),
    "list": (("st-arc", "list"), True),
    "start": (("st-arc", "start", ALPHA, "--key", ZA), True),
    "adopt": (("st-arc", "adopt", ALPHA, "--key", ZA), True),
    "bind": (("st-arc", "bind", ALPHA), True),
    "close": (("st-arc", "close", ALPHA), True),
    "harvest": (("st-harvest",), False),
    "arc-harvest": (("st-harvest", "--arc", ALPHA), False),
    # ruled 2026-12-17 (AB-D37 (5) says every command): st-rotate reads the tracking root too
    "rotate": (("st-rotate", "--dry-run"), False),
}

V11_REGISTER = """\
version: 1
roles:
  current-status:
    file: .claude/session-context.md
    locator: {type: ref_block, key: current-status}
    write_mode: replace
"""
V11_CONTEXT = "# Context\n\n<!-- ref:current-status -->\nthe status\n<!-- /ref:current-status -->\n"
V11_RESUME = "version: 1\nsteps:\n  - kind: region\n    role: current-status\n"

#: The controls: ``(state, argv, exit code, words the answer holds)`` — each answers as a tracked project does.
CONTROLS = {
    "v11-summary": (V11, ("st-resume",), 0, "the status"),
    "v11-harvest": (V11, ("st-harvest",), 0, "init"),
    "v11-rotate": (V11, ("st-rotate", "--dry-run"), 0, "no rotation needed"),
    "schema-2-summary": (SCHEMA_2, ("st-resume",), 0, "SESSION RESUME"),
    "schema-2-list": (SCHEMA_2, ("st-arc", "list"), 0, ""),
    "schema-2-harvest": (SCHEMA_2, ("st-harvest",), 0, "init"),
    "unusable-store-summary": (UNUSABLE_STORE, ("st-resume",), 2, "sessiontracking.root"),
    "unusable-store-abort": (UNUSABLE_STORE, ("st-handoff", "--abort", "a-handle"), 2, "sessiontracking.root"),
    "unusable-store-list": (UNUSABLE_STORE, ("st-arc", "list"), 2, "sessiontracking.root"),
    "unusable-store-harvest": (UNUSABLE_STORE, ("st-harvest",), 0, "init"),
    "named-register-region": (NAMED_REGISTER, ("st-resume", "--registry", "{register}", "--region", "current-status"),
                              0, "the status"),
    "named-register-abort": (NAMED_REGISTER, ("st-handoff", "--registry", "{register}", "--abort", "a-handle"),
                             1, "a-handle"),
    # as on the engine before: a traceback (a register that cannot be read is no refusal of st-resume's) — reported
    "unreadable-register-summary": (UNREADABLE_REGISTER, ("st-resume",), 1, "PermissionError"),
    "unreadable-tracking-harvest": (UNREADABLE_TRACKING, ("st-harvest",), 0, "init"),
    # roots that cannot be resolved (a relative setting) stop nothing for plain st-harvest: it reads no register
    "relative-setting-harvest": (RELATIVE_SETTING, ("st-harvest",), 0, "init"),
}


# ---- the vocabulary: a project, and the commands ---------------------------------------------------------------------

def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))


class World:
    """A project, `my project` (a space in its path), with one commit; HOME and CODEX_HOME inside ``tmp_path``."""

    def __init__(self, tmp_path: Path, engine: Path):
        self.base, self.engine, self.home = tmp_path, engine, tmp_path / "home"
        self.home.mkdir()
        self.project = tmp_path / "my project"
        self.env = self.env_with_path(f"{engine}{os.pathsep}{os.environ['PATH']}")

    def env_with_path(self, path: str) -> dict:
        env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_") and k != "SESSION_TRACKING_ROOT"}
        env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", GIT_AUTHOR_NAME="t",
                   GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t", HOME=str(self.home),
                   CODEX_HOME=str(self.home / ".codex"), LOCALAPPDATA=str(self.home / "AppData" / "Local"), PATH=path)
        return env

    def run(self, *argv: str, cwd: Path = None) -> subprocess.CompletedProcess:
        return subprocess.run(list(argv), cwd=cwd or self.project, env=self.env, capture_output=True,
                              encoding="utf-8")

    def git(self, *args: str) -> str:
        done = self.run("git", *args)
        assert done.returncode == 0, f"git {' '.join(args)} failed: {done.stderr}"
        return done.stdout

    def committed(self, message: str, *names: str) -> None:
        self.git("add", *names)
        self.git("commit", "-q", "-m", message)

    def said(self) -> str:
        """The sentence, for this project."""
        return NOT_TRACKED.format(project=self.project)

    def shut(self, folder: Path) -> None:
        """``folder`` made one that cannot be opened (mode 0) — until ``reopened``."""
        folder.chmod(0)
        self.shut_folders = [*getattr(self, "shut_folders", []), folder]

    def reopened(self) -> None:
        """Every folder ``shut`` opened again, so that pytest can remove the world."""
        for folder in getattr(self, "shut_folders", []):
            folder.chmod(0o755)


def given_a_project(tmp_path: Path, engine: Path) -> World:
    """A project on `main` with one commit, `init`, and its payload file beside it (outside the project)."""
    world = World(tmp_path, engine)
    world.project.mkdir()
    world.git("init", "-q", "-b", "main")
    _write(world.project / "code.txt", "0\n")
    world.committed("init", "code.txt")
    _write(tmp_path / PAYLOAD, "---\nsession_title: A session\n---\n")
    return world


def a_project_in_state(tmp_path: Path, engine: Path, state: str) -> World:
    """A project that is not tracked: ``bare``; holding `.claude/settings.json` alone (committed); or an empty
    `.tracking/`."""
    world = given_a_project(tmp_path, engine)
    if state == SETTINGS_ONLY:
        _write(world.project / ".claude" / "settings.json", "{}\n")
        world.committed("settings", ".claude/settings.json")
    if state == EMPTY_TRACKING:
        (world.project / ".tracking").mkdir()
    return world


def a_tracked_project(tmp_path: Path, engine: Path, state: str) -> World:
    """A control: a v11 project (`.claude/`, schema 1); a schema-2 project (`.tracking/`, the starter); a setting that
    names a store folder that is not there; a project with no register of its own whose register is NAMED — in
    ``world.base / "elsewhere"``, its file under the project's `.claude/`; a v11 project whose `.claude/handoff/`
    cannot be searched (whether its register is there cannot be told); one whose `.tracking/` cannot be opened; or one
    with no register whose setting is a relative path."""
    world = given_a_project(tmp_path, engine)
    if state in (V11, UNREADABLE_REGISTER):
        for name, text in (("handoff/registry.yaml", V11_REGISTER), ("session-context.md", V11_CONTEXT),
                           ("resume.yaml", V11_RESUME)):
            _write(world.project / ".claude" / name, text)
        world.committed("v11", ".claude")
    if state == SCHEMA_2:
        for name in STARTER:
            _write(world.project / ".tracking" / name, (THE_STARTER / name).read_bytes().decode("utf-8"))
        world.committed("schema 2", ".tracking")
    if state == UNUSABLE_STORE:
        world.git("config", "--local", "sessiontracking.root", str(world.base / "a store that is gone"))
    if state == RELATIVE_SETTING:
        world.git("config", "--local", "sessiontracking.root", "a/relative/store")
    if state == NAMED_REGISTER:
        _write(world.base / "elsewhere" / "registry.yaml", V11_REGISTER)
        _write(world.project / ".claude" / "session-context.md", V11_CONTEXT)
    if state == UNREADABLE_REGISTER:
        world.shut(world.project / ".claude" / "handoff")
    if state == UNREADABLE_TRACKING:
        (world.project / ".tracking").mkdir()
        world.shut(world.project / ".tracking")
    return world


def a_path_with_one_harness(world: World) -> None:
    """The world's PATH: the engine, a stub `claude`, git's folder and `/bin` — and no other `claude` or `codex`, so
    `st-tracking install` takes the one harness without asking."""
    stubs = world.base / "stubs"
    _write(stubs / "claude", "#!/bin/sh\nexit 0\n")
    (stubs / "claude").chmod(0o755)
    path = os.pathsep.join([str(world.engine), str(stubs), str(Path(shutil.which("git")).parent), "/bin"])
    strays = {p: shutil.which(p, path=path) for p in ("claude", "codex")
              if shutil.which(p, path=path) and Path(shutil.which(p, path=path)).parent != stubs}
    assert not strays, f"the PATH of the world finds a harness outside the stubs: {strays}"
    world.env = world.env_with_path(path)


def when_run(world: World, argv: tuple) -> subprocess.CompletedProcess:
    """``argv`` run from the project, its payload named by its path, a register named by its path."""
    named = {PAYLOAD: str(world.base / PAYLOAD), "{register}": str(world.base / "elsewhere" / "registry.yaml")}
    return world.run(*(named.get(arg, arg) for arg in argv))


def the_project_as_it_is(world: World) -> dict:
    """Every file's bytes under the project (git's own folder left out) and under the world's base outside it, git's
    status and HEAD — what "left as it was" compares."""
    files = {str(path): hashlib.sha256(path.read_bytes()).hexdigest() for path in sorted(world.base.rglob("*"))
             if path.is_file() and ".git" not in path.relative_to(world.base).parts}
    folders = sorted(str(path) for path in world.base.rglob("*") if path.is_dir() and ".git" not in path.parts)
    return {"files": files, "folders": folders, "status": world.git("status", "--porcelain", "--untracked-files=all"),
            "head": world.git("rev-parse", "HEAD")}


def the_remedies(sentence: str) -> list:
    """The commands the sentence prints, in its order."""
    return REMEDY.findall(sentence)


# ---- the verdicts ---------------------------------------------------------------------------------------------------

def then_it_said_the_project_is_not_tracked(world: World, done: subprocess.CompletedProcess, as_json: bool,
                                            program: str) -> None:
    """Exit 2 and the one sentence, whole: as the JSON `error` of `st-handoff` and `st-arc`, or on stderr after the
    program's name; nothing else on either stream.
    """
    assert done.returncode == 2, f"Expected exit code 2, got {done.returncode}: {done.stdout!r} {done.stderr!r}"
    if as_json:
        expected_stdout = json.dumps({"status": "error", "reason": world.said()}) + "\n"
        assert done.stdout == expected_stdout, f"Unexpected stdout: {done.stdout}"
        assert done.stderr == "", f"Expected empty stderr, got: {done.stderr}"
    else:
        expected_stderr = f"{program}: {world.said()}\n"
        assert done.stdout == "", f"Expected empty stdout, got: {done.stdout}"
        assert done.stderr == expected_stderr, f"Unexpected stderr: {done.stderr}"


def then_the_project_is_as_it_was(world: World, before: dict) -> None:
    """Every file and folder of the world, git's status and HEAD are what they were before the command."""
    current_state = the_project_as_it_is(world)
    differing = [key for key in before if current_state.get(key) != before[key]]
    assert not differing, f"Changed: {differing}: before {[before[k] for k in differing]}, after " \
                          f"{[current_state.get(k) for k in differing]}"


def then_it_answered_as_a_tracked_project(done: subprocess.CompletedProcess, rc: int, words: str) -> None:
    """The exit code a tracked project answers with, the words it says, and nothing of the sentence of a project that
    is not tracked.
    """
    assert done.returncode == rc, f"Expected exit code {rc}, got {done.returncode}: {done.stdout!r} {done.stderr!r}"
    assert IS_NOT_TRACKED not in done.stdout, f"Unexpected IS_NOT_TRACKED in stdout: {done.stdout}"
    assert IS_NOT_TRACKED not in done.stderr, f"Unexpected IS_NOT_TRACKED in stderr: {done.stderr}"
    if words:
        assert words in done.stdout or words in done.stderr, f"Expected '{words}' in stdout or stderr, got stdout: " \
                                                             f"{done.stdout}, stderr: {done.stderr}"


# ---- every reading command, where nothing is tracked: a family -------------------------------------------------------

@pytest.mark.parametrize("command", list(READING_COMMANDS))
@pytest.mark.parametrize("state", NOT_TRACKED_STATES)
def test_every_reading_command_says_the_project_is_not_tracked(tmp_path, st_engine, state, command):
    """
    Every command that reads tracking answers a project that is not tracked with the one sentence, exit 2, before
    anything else — and leaves the project as it was.
    """
    world = a_project_in_state(tmp_path, st_engine, state)
    argv, as_json = READING_COMMANDS[command]
    before = the_project_as_it_is(world)

    done = when_run(world, argv)

    then_it_said_the_project_is_not_tracked(world, done, as_json, argv[0])
    then_the_project_is_as_it_was(world, before)


# ---- the controls: where the guard must not fire -----------------------------------------------------------------------

@pytest.mark.parametrize("control", list(CONTROLS))
def test_a_tracked_project_answers_as_before(tmp_path, st_engine, control):
    """
    A v11 project, a schema-2 project, a setting that names a store that cannot be used, a register named with
    `--registry`: each is tracked, and answers as it did before the sentence existed.
    """
    state, argv, rc, words = CONTROLS[control]
    world = a_tracked_project(tmp_path, st_engine, state)

    try:
        done = when_run(world, argv)
    finally:
        world.reopened()

    then_it_answered_as_a_tracked_project(done, rc, words)


# ---- each remedy, run as printed: a story ------------------------------------------------------------------------------

@pytest.mark.parametrize("remedy", [0, 1], ids=["install", "init"])
def test_each_remedy_the_sentence_prints_starts_tracking_when_run_as_printed(tmp_path, st_engine, remedy):
    """
    Each command the sentence prints, run as printed — `init --external` followed by the folder the sentence asks for
    in words (4.2-5, mend 14: no placeholder) — makes the project tracked: the summary and the harvest answer as in a
    tracked project.
    """
    world = given_a_project(tmp_path, st_engine)
    a_path_with_one_harness(world)
    refused = world.run("st-resume")
    remedies = the_remedies(refused.stderr)
    assert len(remedies) == 2 and "followed by a folder you choose" in refused.stderr, f"the sentence prints {remedies}"
    chosen = " " + shlex.quote(str(world.base / "tracking files")) if remedies[remedy].startswith(
        "st-tracking init") else ""
    printed = remedies[remedy] + chosen

    done = world.run(*shlex.split(printed))

    assert done.returncode == 0, f"{printed!r} exited {done.returncode}: {done.stdout} {done.stderr}"
    resumed, harvested = world.run("st-resume"), world.run("st-harvest")
    assert (resumed.returncode, IS_NOT_TRACKED in resumed.stderr) == (0, False), f"{resumed.stdout} {resumed.stderr}"
    assert harvested.returncode == 0, f"Harvest command failed after remedy: {harvested.stderr}"


# ---- the structural one-off --------------------------------------------------------------------------------------------

def test_a_resume_yaml_naming_a_register_elsewhere_does_not_track_the_project(tmp_path, st_engine):
    """
    Pins a reading of "not tracked" (Claude's, in the report): a resume.yaml whose `registry:` names a register
    elsewhere is no register where the lookup looks — the summary says the project is not tracked.
    """
    world = given_a_project(tmp_path, st_engine)
    _write(world.project / ".claude" / "resume.yaml", "version: 1\nregistry: docs/reg.yaml\nsteps: []\n")
    _write(world.project / "docs" / "reg.yaml", V11_REGISTER)

    done = world.run("st-resume")

    then_it_said_the_project_is_not_tracked(world, done, False, "st-resume")
