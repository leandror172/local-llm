"""The watch list, end to end (session-arcs step 2.4; ARC-D6 item 2).

"The watch list stays HAND-WRITTEN … It becomes a watch-list region, split arc / shared." The step
adds NO engine code: a watch list is two register roles — one `scope: shared`, one `scope: arc`,
both `write_mode: replace` — and two `region` steps in resume.yaml. Everything it needs was built
by steps 1.2–2.1, which find a region by its role's scope and never by its name. Measured on a
scratch repository before this file was written (2026-12-09); this file is that run, kept.

Decided by the user (2026-12-09):

- the step delivers this scenario and no source change;
- **an arc's handoff writes the arc's own list.** The shared list changes only for what concerns
  every arc — when an arc closes, or from a session outside any arc. A rule for the handoff skill
  (step 4.2) and llm's migration (5.2), not enforced by the handoff. Why: llm's single list was
  rewritten at 10 of its last 13 handoffs and names 59 of 76 open tasks; kept shared and written
  that way, two arcs would conflict on it at every merge. `test_two_arcs_…` shows both halves — the
  rule kept, both arcs merge cleanly; the rule broken, the merge conflicts in the shared file, and
  only there (loudly: a conflict, never a silent overwrite).

Through the real launchers (`conftest.st_engine`), PATH and cwd pinned, on a scratch repository per
test. Self-contained on purpose — the mutation tool copies one test file plus conftest.py.
"""

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="git not available")

REGISTRY = """\
version: 2
roles:
  watch-list:
    scope: shared
    file: context.md
    locator: {type: ref_block, key: watch-list}
    write_mode: replace
  arc-watch-list:
    scope: arc
    file: arcs/{arc}/context.md
    locator: {type: ref_block, key: watch-list}
    write_mode: replace
  backlog:
    scope: shared
    file: tasks.md
    locator: {type: ref_block, key: backlog}
    write_mode: append
  done:
    scope: shared
    file: tasks.md
    locator: {type: checklist, scope: file}
    write_mode: checkoff
"""
RESUME = """\
version: 1
steps:
  - kind: region
    role: watch-list
    title: "-- watch list, shared --"
    fallback: "(nothing on the shared watch list)"
  - kind: region
    role: arc-watch-list
    title: "-- watch list, this arc --"
    fallback: "(nothing on this arc's watch list)"
"""
TRACK = ".claude"
SHARED_FILE = f"{TRACK}/context.md"
SHARED_AT_FIRST = "- T-1 matters to every arc"
CONTEXT = f"# Context\n\n<!-- ref:watch-list -->\n{SHARED_AT_FIRST}\n<!-- /ref:watch-list -->\n"
TASKS = "# Tasks\n\n<!-- ref:backlog -->\n- [ ] T-1 a shared task\n<!-- /ref:backlog -->\n"

SHARED_TITLE, ARC_TITLE = "-- watch list, shared --", "-- watch list, this arc --"
NOTHING_ON_THE_ARCS = "(nothing on this arc's watch list)"
ALPHA, BETA = "alpha", "beta"
KEYS = {ALPHA: "ZA", BETA: "ZB"}

# The refusal's own words.
STALE_SHARED = "role 'watch-list' in context.md changed since this block was written against it"


def _env(engine: Path) -> dict:
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_") and k != "SESSION_TRACKING_ROOT"}
    env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", GIT_AUTHOR_NAME="t",
               GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t")
    env["PATH"] = f"{engine}{os.pathsep}{env['PATH']}"
    return env


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))


def _payload(title: str, sections: str) -> str:
    return (f"---\nsession_title: {title}\n---\n## role: log-entry\n\n### summary\n{title}.\n\n"
            f"### what_was_done\n- worked\n\n{sections}")


class Story:
    """One scratch repository on `main`, with a schema-2 register that has the two watch-list roles."""

    def __init__(self, repo: Path, engine: Path):
        self.repo, self.env = repo, _env(engine)
        repo.mkdir(parents=True)
        _write(repo / TRACK / "handoff" / "registry.yaml", REGISTRY)
        _write(repo / TRACK / "resume.yaml", RESUME)
        _write(repo / SHARED_FILE, CONTEXT)
        _write(repo / TRACK / "tasks.md", TASKS)
        _write(repo / ".gitignore", f"{TRACK}/local/\n")
        self.git("init", "-q", "-b", "main")
        self.git("add", TRACK, ".gitignore")
        self.git("commit", "-q", "-m", "tracking")

    # -- the commands --
    def run(self, *command: str) -> subprocess.CompletedProcess:
        return subprocess.run(list(command), cwd=self.repo, env=self.env, capture_output=True, encoding="utf-8")

    def git(self, *args: str, check: bool = True) -> subprocess.CompletedProcess:
        done = self.run("git", *args)
        if check and done.returncode != 0:
            raise AssertionError(f"git {' '.join(args)} failed: {done.stderr}{done.stdout}")
        return done

    def start(self, arc: str) -> None:
        """`st-arc start` from `main`: the checkout moves to the arc's new branch."""
        self.git("checkout", "-q", "main")
        done = self.run("st-arc", "start", arc, "--key", KEYS[arc], "--from", "main")
        assert done.returncode == 0 and json.loads(done.stdout)["status"] == "committed", done.stdout + done.stderr

    def summary(self, *argv: str) -> list:
        done = self.run("st-resume", *argv)
        assert (done.returncode, done.stderr) == (0, ""), done.stderr
        return done.stdout.splitlines()

    def base_of(self, role: str, arc: str = None) -> str:
        fetched = self.run("st-resume", "--region", role, *(["--arc", arc] if arc else []))
        assert fetched.returncode == 0, fetched.stderr
        return fetched.stdout.splitlines()[0][len("base: "):]

    def stage(self, arc: str, title: str, *, arcs_list: str, shared_list: str = None, shared_base: str = None) -> dict:
        """Stage a handoff of ``arc`` that rewrites the arc's list — and the shared one when given."""
        sections = f"## role: arc-watch-list base: {self.base_of('arc-watch-list', arc)}\n{arcs_list}\n"
        if shared_list is not None:
            sections += f"\n## role: watch-list base: {shared_base or self.base_of('watch-list')}\n{shared_list}\n"
        payload = self.repo / TRACK / "local" / "pending.md"
        _write(payload, _payload(title, sections))
        return json.loads(self.run("st-handoff", "--payload", str(payload), "--arc", arc).stdout)

    def hand_off(self, arc: str, title: str, **lists) -> dict:
        staged = self.stage(arc, title, **lists)
        assert staged["status"] == "stage_ok", staged
        done = json.loads(self.run("st-handoff", "--id", staged["handle"]).stdout)
        assert done["status"] == "committed", done
        return done

    # -- what is there --
    def read(self, rel: str) -> str:
        return (self.repo / rel).read_bytes().decode("utf-8")

    def head(self) -> str:
        return self.git("rev-parse", "HEAD").stdout.strip()

    def committed_files(self) -> list:
        return sorted(self.git("show", "--name-only", "--format=", "HEAD").stdout.split())


@pytest.fixture
def story(tmp_path, st_engine) -> Story:
    return Story(tmp_path / "proj", st_engine)


def _section(lines: list, title: str) -> list:
    """The lines a summary prints under ``title``, up to the next title; ``None`` when it is not there."""
    if title not in lines:
        return None
    rest = lines[lines.index(title) + 1:]
    stop = next((i for i, line in enumerate(rest) if line.startswith("-- ")), len(rest))
    return rest[:stop]


# ---- a new arc ------------------------------------------------------------------------------------

def test_a_new_arc_starts_with_an_empty_watch_list_of_its_own(story):
    story.start(ALPHA)

    assert story.read(f"{TRACK}/arcs/{ALPHA}/context.md") == (
        f"# {ALPHA}\n\n## watch-list\n\n<!-- arc:watch-list -->\n<!-- /arc:watch-list -->\n")
    lines = story.summary(ALPHA)
    assert _section(lines, SHARED_TITLE) == [SHARED_AT_FIRST]
    assert _section(lines, ARC_TITLE) == [NOTHING_ON_THE_ARCS]


def test_a_summary_for_no_arc_shows_the_shared_list_and_no_arcs(story):
    story.start(ALPHA)
    story.hand_off(ALPHA, "First", arcs_list="- ZA-1 blocks this arc")

    assert story.summary() == [SHARED_TITLE, SHARED_AT_FIRST]


# ---- a handoff writes them ------------------------------------------------------------------------

def test_one_handoff_rewrites_both_lists_in_one_commit(story):
    story.start(ALPHA)

    story.hand_off(ALPHA, "Both lists", arcs_list="- ZA-1 blocks this arc\n- ZA-2 found on the way",
                   shared_list="- T-1 matters to every arc — two sessions old now")

    assert {SHARED_FILE, f"{TRACK}/arcs/{ALPHA}/context.md"} <= set(story.committed_files())
    lines = story.summary(ALPHA)
    assert _section(lines, SHARED_TITLE) == ["- T-1 matters to every arc — two sessions old now"]
    assert _section(lines, ARC_TITLE) == ["- ZA-1 blocks this arc", "- ZA-2 found on the way"]


def test_a_shared_list_another_session_rewrote_is_not_overwritten(story):
    """ARC-D12's stale-base check is what makes a hand-written shared list safe in one checkout."""
    story.start(ALPHA)
    read_before = story.base_of("watch-list")
    story.hand_off(ALPHA, "The other session", arcs_list="- ZA-1", shared_list="- T-1, as the other session left it")
    head, shared = story.head(), story.read(SHARED_FILE)

    refused = story.stage(ALPHA, "Written against the old list", arcs_list="- ZA-1\n- ZA-2",
                          shared_list="- T-1, from what was read before", shared_base=read_before)

    assert refused["status"] == "payload_error" and STALE_SHARED in refused["reason"], refused
    assert (story.head(), story.read(SHARED_FILE)) == (head, shared)
    assert "- ZA-2" not in story.read(f"{TRACK}/arcs/{ALPHA}/context.md")  # nothing was written, the arc's list included


# ---- reading it from elsewhere --------------------------------------------------------------------

def test_from_another_branch_the_arcs_list_is_its_branchs_and_the_shared_list_is_this_checkouts(story):
    story.start(ALPHA)
    story.hand_off(ALPHA, "Both lists", arcs_list="- ZA-1 blocks this arc",
                   shared_list="- T-1, as the arc's branch has it")
    story.git("checkout", "-q", "main")

    lines = story.summary(ALPHA)

    assert not (story.repo / TRACK / "arcs").exists()  # the control: main does not hold the arc
    assert any("read from refs/heads/alpha" in line for line in lines)
    assert _section(lines, ARC_TITLE) == ["- ZA-1 blocks this arc"]
    assert _section(lines, SHARED_TITLE) == [SHARED_AT_FIRST]  # main's own: the arc has not merged


# ---- two arcs -------------------------------------------------------------------------------------

@pytest.mark.parametrize("each_rewrites_the_shared_list", [False, True], ids=["own-lists-only", "shared-list-too"])
def test_two_arcs_merge_cleanly_when_each_writes_its_own_list(story, each_rewrites_the_shared_list):
    """The reason for the rule. With it, both arcs merge into `main` untouched by hand; without it the
    second merge conflicts — in the shared file, and nowhere else."""
    for arc in (ALPHA, BETA):
        story.start(arc)
        shared = f"- T-1, as {arc} sees it" if each_rewrites_the_shared_list else None
        story.hand_off(arc, f"{arc} hands off", arcs_list=f"- {KEYS[arc]}-1 blocks {arc}", shared_list=shared)
    story.git("checkout", "-q", "main")

    first = story.git("merge", "--no-ff", "-q", "-m", "merge alpha", ALPHA, check=False)
    second = story.git("merge", "--no-ff", "-q", "-m", "merge beta", BETA, check=False)

    assert first.returncode == 0, first.stdout + first.stderr
    conflicted = story.git("diff", "--name-only", "--diff-filter=U").stdout.split()
    if each_rewrites_the_shared_list:
        assert second.returncode != 0 and conflicted == [SHARED_FILE]
        return
    assert (second.returncode, conflicted) == (0, [])
    assert _section(story.summary(), SHARED_TITLE) == [SHARED_AT_FIRST]
    assert _section(story.summary(ALPHA), ARC_TITLE) == ["- ZA-1 blocks alpha"]
    assert _section(story.summary(BETA), ARC_TITLE) == ["- ZB-1 blocks beta"]


# ---- closing --------------------------------------------------------------------------------------

def test_closing_an_arc_prints_its_watch_list_with_the_base_a_promotion_needs(story):
    """ARC-D8: "the user chooses which of its … watch-list rows to promote to shared" — close prints
    them; promoting is then a normal handoff to the shared role (AB-D22 (3))."""
    story.start(ALPHA)
    story.hand_off(ALPHA, "Before closing", arcs_list="- ZA-1 still matters after this arc")
    base = story.base_of("arc-watch-list", ALPHA)

    done = story.run("st-arc", "close", ALPHA)

    closed = json.loads(done.stdout)
    assert (done.returncode, closed["status"]) == (0, "committed"), done.stdout + done.stderr
    assert [region["role"] for region in closed["regions"]] == ["arc-watch-list"]  # the arc's, found by scope
    printed = {region["role"]: region for region in closed["regions"]}
    assert printed["arc-watch-list"]["interior"] == "- ZA-1 still matters after this arc\n"
    assert printed["arc-watch-list"]["base"] == base
