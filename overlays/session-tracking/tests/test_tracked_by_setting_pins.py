"""A project tracked by its SETTING alone — a store named by `git config sessiontracking.root`, no register in the project —
is refused in the command's own words, never as a project that is not tracked (T-262: a3, t2, t4 of T-232's measure).

**Written in the executable-spec style (`docs/patterns/test-authoring-executable-spec.md`), triaged per test:** the file is
one state → verdict family — what the store's register is × the command that refuses it, ONE verdict
(`then_it_refused_in_its_own_words`), parametrized. No sequence varies, so there is no `given_`: a builder noun, the
command, the verdict.

Every command runs through the real launchers (`conftest.st_engine`) with HOME and CODEX_HOME inside `tmp_path`; nothing
here imports the package's code. The world is built in the test's body; a helper FAILS, it never ERRORS; the vocabulary
lives here (the mutation tool copies one test file plus conftest.py).
"""

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="git not available")

# ---- the vocabulary: constants -------------------------------------------------------------------------------------

#: What the store's register is: as `st-tracking init --external` wrote it (schema 2); a text that is no YAML; gone.
AS_INIT_WROTE_IT, NO_YAML, NOT_THERE = "as-init-wrote-it", "no-yaml", "not-there"
A_TEXT_THAT_IS_NO_YAML = "roles: [unclosed\n"
GIT_IDENTITY = "[user]\n\tname = t\n\temail = t@t\n"

LIST, ROTATE = ("st-arc", "list"), ("st-rotate", "--dry-run")

#: The refusals, whole, for the project and the store they name.
IT_IS_NO_YAML = "Invalid YAML format in {store}/handoff/registry.yaml"
NOTHING_TO_ROTATE = ("this repository's register is schema 2: every session is written as a file of its own, so there is no "
                     "session log to rotate — and rotating a log left from before the migration would archive entries "
                     "nothing writes any more")
NOT_AT_THIS_ROOT = ("the tracking root resolves to {store}, but st-rotate runs register schema 1 only, whose file: paths are "
                    "fixed at {project}/.claude — the handoff would write to both places. Unset $SESSION_TRACKING_ROOT and "
                    "`git config --local --unset sessiontracking.root`, or move this repository's register to schema 2, "
                    "whose paths hang off the tracking root.")

#: ``(what the store's register is, the command, its refusal)``.
REFUSALS = {
    "list-no-yaml": (NO_YAML, LIST, IT_IS_NO_YAML),
    "rotate-no-yaml": (NO_YAML, ROTATE, IT_IS_NO_YAML),
    "rotate-schema-2": (AS_INIT_WROTE_IT, ROTATE, NOTHING_TO_ROTATE),
    "rotate-no-register": (NOT_THERE, ROTATE, NOT_AT_THIS_ROOT),
}


# ---- the vocabulary: a project, its store, and the commands ----------------------------------------------------------

class World:
    """A project, `my project` (a space in its path), and the folder `a store` beside it; HOME inside ``tmp_path``."""

    def __init__(self, tmp_path: Path, engine: Path):
        self.project, self.store, self.home = tmp_path / "my project", tmp_path / "a store", tmp_path / "home"
        self.register = self.store / "handoff" / "registry.yaml"
        inherited = {k: v for k, v in os.environ.items() if not k.startswith(("GIT_", "XDG_"))}
        self.env = {**inherited, "HOME": str(self.home), "CODEX_HOME": str(self.home / ".codex"),
                    "LOCALAPPDATA": str(self.home / "AppData" / "Local"),
                    "PATH": f"{engine}{os.pathsep}{os.environ['PATH']}"}

    def run(self, *argv: str) -> subprocess.CompletedProcess:
        return subprocess.run(list(argv), cwd=self.project, env=self.env, capture_output=True, encoding="utf-8")

    def done(self, *argv: str) -> None:
        """``argv`` run, and it succeeded."""
        ran = self.run(*argv)
        assert ran.returncode == 0, f"{' '.join(argv)} failed: {ran.stdout!r} {ran.stderr!r}"


def a_project_tracked_by_its_setting_alone(tmp_path: Path, engine: Path, register: str) -> World:
    """A repository whose store `st-tracking init --external` made and named in the clone's setting; the store's register
    is then what ``register`` says. The project itself holds nothing but its `.git`."""
    world = World(tmp_path, engine)
    for folder in (world.project, world.home):
        folder.mkdir()
    (world.home / ".gitconfig").write_text(GIT_IDENTITY, encoding="utf-8")
    world.done("git", "init", "-q", "-b", "main")
    world.done("st-tracking", "init", "--external", str(world.store))
    if register == NO_YAML:
        world.register.write_text(A_TEXT_THAT_IS_NO_YAML, encoding="utf-8")
    if register == NOT_THERE:
        world.register.rename(world.register.with_name("moved-away.yaml"))
    held = [path.name for path in world.project.iterdir()]
    assert held == [".git"], f"the project holds more than its .git, so not its setting alone may track it: {held}"
    return world


# ---- the verdict ----------------------------------------------------------------------------------------------------

def then_it_refused_in_its_own_words(world: World, done: subprocess.CompletedProcess, program: str, words: str) -> None:
    """Exit 2 and the refusal, whole: as the JSON `reason` of `st-arc`, or on stderr after `st-rotate`'s name; nothing
    else on either stream."""
    refusal = words.format(project=world.project, store=world.store)
    as_json = json.dumps({"status": "error", "reason": refusal}) + "\n"
    expected = (as_json, "") if program == "st-arc" else ("", f"{program}: {refusal}\n")
    assert (done.stdout, done.stderr) == expected, f"Unexpected answer: {done.stdout!r} {done.stderr!r}"
    assert done.returncode == 2, f"Expected exit code 2, got {done.returncode}"


# ---- a setting alone tracks the project: a family ----------------------------------------------------------------------

@pytest.mark.parametrize("case", list(REFUSALS))
def test_where_a_setting_alone_tracks_the_project_the_refusal_is_the_commands_own(tmp_path, st_engine, case):
    """
    The setting makes the project tracked, so `st-arc list` and `st-rotate` say what the store's register is — no YAML, of
    schema 2, or not there, which `st-rotate` answers by the root it does not run at — and not that nothing is tracked.
    """
    register, command, words = REFUSALS[case]
    world = a_project_tracked_by_its_setting_alone(tmp_path, st_engine, register)

    done = world.run(*command)

    then_it_refused_in_its_own_words(world, done, command[0], words)
