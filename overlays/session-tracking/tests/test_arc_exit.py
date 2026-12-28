"""Phase 1's exit test, end to end (session-arcs build plan, the "Exit:" paragraph under the Phase 1
table; ARC-D5, ARC-D6, ARC-D8, ARC-D11, ARC-D13, AB-D21, AB-D22).

"A scratch repo with two arcs in two worktrees, each handing off twice, then both merged to the
default branch: no lost update, no duplicate id or handle, every arc marker intact; a colliding key
(`GPT`) refused at `start`; a handoff from the wrong branch and from a detached HEAD refused."

Built literally, through the real launchers (`conftest.st_engine`) with PATH and cwd pinned, on a
scratch repository with a local bare remote:

1. `main` holds a schema-2 register, the shared context and task files, and a README that says
   "GPT-5". Pushed; `origin/HEAD` -> main.
2. `st-arc start alpha --key ZA --worktree` and `st-arc start beta --key ZB --worktree`, from the main
   checkout, which never moves: two sibling worktrees.
3. In each worktree: a project commit, then handoff 1 (`st-resume --region … --arc` for the base, then
   `st-handoff` stage + promote) replacing the arc's status and filing tasks to the arc's OWN file.
4. alpha's branch is merged into main (`--no-ff`, as a PR would) and beta's worktree merges main —
   that is how beta comes to hold alpha's task file, and only that makes a CROSS-ARC checkoff
   possible: arcs start from the default branch, and neither branch otherwise holds the other's
   folder.
5. Handoff 2 in each: replace the status again; beta checks off alpha's `ZA-1` (cross-arc), alpha
   checks off its own `ZA-3` and files `ZA-4`; in the `shared-filing` variant each ALSO files one task
   to the SHARED file (alpha `ZA-5`, beta `ZB-4`). A project commit after each.
6. Both merged into main (`--no-ff`). **AB-D21: two arcs filing to the shared file conflict LOUDLY at
   merge — no `merge=union`** — so in `shared-filing` the beta merge conflicts in `.claude/tasks.md`,
   and only there; it is resolved as a user would (keep both lines). In `own-files-only` nothing
   conflicts: the shared file is what collides, nothing else does. The cross-arc checkoff and
   alpha's own edits to alpha's task file are lines apart, so they merge cleanly (the adjacent case
   conflicts — test_handoff_v2_tasks.py).

Then the merged tree is read. The rest of the story (a key refused, a handoff from the wrong branch
and from a detached HEAD, `close` after the merge-back) runs on a COPY of the merged repository per
test (`git worktree repair` re-links the copied worktrees), so no test depends on another's writes.

**AB-D23 — an arc that has moved on elsewhere.** After `bind` (or `close`) on main, alpha's OLD
worktree still holds `status: open, branch: alpha`. Its handoff reads the other refs (`st-arc`'s
reader: local branches and remote-tracking refs as they are, never fetched) and is refused when one
of them holds a record of alpha that differs in `status` or `branch` AND is news to this checkout —
the commit that last changed that `arc.yaml` there is not in HEAD's history. A record that is merely
older — a sibling that synced main, the branch a bind left — refuses nothing (the control runs in
both variants); nor does news that changes neither field, nor a record that cannot be read.
Self-contained on purpose — the mutation tool copies one test file plus conftest.py.
"""

import json
import os
import re
import shutil
import subprocess
from collections import Counter
from dataclasses import replace
from pathlib import Path

import pytest
import yaml

from sessiontracking.arc import dump_arc, parse_arc
from sessiontracking.handoff.verifier import block_markers
from sessiontracking.register.locator import task_ids_on, task_lines

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="git not available")

REGISTRY = """\
version: 2
roles:
  current-status:
    scope: shared
    file: context.md
    locator: {type: ref_block, key: current-status}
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
  arc-status:
    scope: arc
    file: arcs/{arc}/context.md
    locator: {type: ref_block, key: status}
    write_mode: replace
  arc-backlog:
    scope: arc
    file: arcs/{arc}/tasks.md
    locator: {type: ref_block, key: backlog}
    write_mode: append
  arc-done:
    scope: arc
    file: arcs/{arc}/tasks.md
    locator: {type: checklist, scope: file}
    write_mode: checkoff
"""
CONTEXT = "# Context\n\n<!-- ref:current-status -->\nshared status\n<!-- /ref:current-status -->\n"
TASKS = "# Tasks\n\n<!-- ref:backlog -->\n- [ ] T-1 Foo\n<!-- /ref:backlog -->\n"
README = "# proj\n\nWe compared GPT-5 with a local 14B.\n"
PROJECT = "proj"
TRACK = ".claude"
ALPHA, BETA = "alpha", "beta"
KEYS = {ALPHA: "ZA", BETA: "ZB"}
TASK_ID = r"[A-Z][A-Z0-9]{0,5}-[0-9]+"
SHARED_TASKS = f"{TRACK}/tasks.md"

# The refusals' own sentences.
KEY_IN_TEXT = "already occurs as a `GPT-<number>` prefix on 1 tracked line: README.md:3"
WRONG_BRANCH = "arc 'alpha' is bound to branch 'alpha', and this checkout is on 'main'"
DETACHED = "this worktree has no branch (a detached HEAD)"
CLOSE_ELSEWHERE = "arc 'alpha' is bound to branch 'alpha', not 'main' — close runs on the arc's bound branch"
MOVED_ON = "arc 'alpha' has moved on elsewhere: "
CLOSED_ON_MAIN = MOVED_ON + "refs/heads/main says it is closed, on branch 'main'"
BOUND_TO_MAIN = MOVED_ON + "refs/heads/main says it is bound to branch 'main'"
CLOSED_ON_ORIGIN = MOVED_ON + "refs/remotes/origin/alpha says it is closed, on branch 'alpha'"
MERGE_MAIN = "Merge `main` into this branch"
CLOSED_HERE = "arc 'alpha' is closed ("
CLOSE_WOULD = "Closing here would move tasks from files the arc has left"
BIND_WOULD = "Bound here too, two branches would each say the arc is theirs"
LEFTOVER = ("If `main`'s work already landed here another way (a squash-merge, a rebase), it is a leftover and "
            "merging it is the wrong remedy: deleting that branch clears this refusal. That is the user's "
            "decision — ask them, and delete nothing without their confirmation.")
ALPHA_FILE = f"{TRACK}/arcs/{ALPHA}/arc.yaml"


def _env(engine: Path) -> dict:
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_") and k != "SESSION_TRACKING_ROOT"}
    env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", GIT_AUTHOR_NAME="t",
               GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t")
    env["PATH"] = f"{engine}{os.pathsep}{env['PATH']}"
    return env


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))


class Story:
    """The scratch repository: `base/remote.git`, the main checkout `base/proj`, and the worktrees
    `st-arc start --worktree` puts beside it (`base/proj-alpha`, `base/proj-beta`)."""

    def __init__(self, base: Path, engine: Path):
        self.base, self.env = base, _env(engine)
        self.main = base / PROJECT
        self.conflicts = {}
        self.harvests = {}

    def tree(self, arc: str = None) -> Path:
        return self.base / f"{PROJECT}-{arc}" if arc else self.main

    def run(self, *command: str, cwd: Path) -> subprocess.CompletedProcess:
        assert Path(cwd).resolve().is_relative_to(self.base.resolve()), cwd   # never a real repository
        return subprocess.run(list(command), cwd=cwd, env=self.env, capture_output=True, encoding="utf-8")

    def git(self, *args: str, cwd: Path = None, check: bool = True) -> str:
        done = self.run("git", *args, cwd=cwd or self.main)
        if check and done.returncode != 0:
            raise AssertionError(f"git {' '.join(args)} failed: {done.stderr}")
        return done.stdout.strip()

    def arc(self, *args: str, cwd: Path = None):
        done = self.run("st-arc", *args, cwd=cwd or self.main)
        return done.returncode, json.loads(done.stdout)

    def work(self, arc: str, message: str) -> None:
        cwd = self.tree(arc)
        _write(cwd / f"{arc}.txt", f"{message}\n")
        self.git("add", f"{arc}.txt", cwd=cwd)
        self.git("commit", "-q", "-m", message, cwd=cwd)

    def base_of(self, role: str, arc: str, cwd: Path) -> str:
        fetched = self.run("st-resume", "--region", role, "--arc", arc, cwd=cwd)
        assert fetched.returncode == 0, fetched.stderr
        return fetched.stdout.splitlines()[0][len("base: "):]

    def stage(self, payload_text: str, *args: str, cwd: Path) -> dict:
        payload = cwd / TRACK / "local" / "pending.md"
        _write(payload, payload_text)
        return json.loads(self.run("st-handoff", "--payload", str(payload), *args, cwd=cwd).stdout)

    def hand_off(self, arc: str, title: str, status: str, own: list, shared: list = (), checkoffs: list = ()) -> dict:
        """One arc handoff, staged and promoted in the arc's worktree."""
        cwd = self.tree(arc)
        sections = f"## role: arc-status base: {self.base_of('arc-status', arc, cwd)}\n{status}\n\n"
        sections += "## role: arc-backlog\n" + "".join(f"- [ ] {task}\n" for task in own)
        if shared:
            sections += "\n## role: backlog\n" + "".join(f"- [ ] {task}\n" for task in shared)
        staged = self.stage(_payload(title, sections, checkoffs), "--arc", arc, cwd=cwd)
        assert staged["status"] == "stage_ok", staged
        done = json.loads(self.run("st-handoff", "--id", staged["handle"], cwd=cwd).stdout)
        assert done["status"] == "committed", done
        return done

    def stage_arc(self, arc: str, title: str, cwd: Path, *args: str) -> dict:
        """Stage (only) an arc handoff from ``cwd`` that replaces the arc's status."""
        sections = f"## role: arc-status base: {self.base_of('arc-status', arc, cwd)}\n{title}\n"
        return self.stage(_payload(title, sections), "--arc", arc, *args, cwd=cwd)

    def promote(self, handle: str, cwd: Path) -> dict:
        return json.loads(self.run("st-handoff", "--id", handle, cwd=cwd).stdout)

    def abort(self, handle: str, cwd: Path) -> None:
        assert json.loads(self.run("st-handoff", "--abort", handle, cwd=cwd).stdout)["status"] == "aborted"

    def rewrite_arc(self, arc: str, cwd: Path, message: str, **changes) -> None:
        """Commit, in ``cwd``, the arc's ``arc.yaml`` with ``changes`` — a hand edit."""
        rel = f"{TRACK}/arcs/{arc}/arc.yaml"
        _write(cwd / rel, dump_arc(replace(parse_arc(self.read(rel, cwd), source=rel), **changes)))
        self.git("add", rel, cwd=cwd)
        self.git("commit", "-q", "-m", message, cwd=cwd)

    def merge(self, branch: str, cwd: Path = None, label: str = "") -> None:
        """`git merge --no-ff`; a conflict is recorded under ``label`` and resolved as a user would:
        every conflicted file keeps both sides' lines, ours first."""
        cwd = cwd or self.main
        merged = self.run("git", "merge", "--no-ff", "--no-edit", branch, cwd=cwd)
        unmerged = self.git("diff", "--name-only", "--diff-filter=U", cwd=cwd).splitlines()
        if merged.returncode == 0:
            assert unmerged == []
            return
        assert unmerged, merged.stdout + merged.stderr
        self.conflicts[label or branch] = unmerged
        for rel in unmerged:
            _write(cwd / rel, _keep_both(self.read(rel, cwd)))
            self.git("add", rel, cwd=cwd)
        self.git("commit", "-q", "--no-edit", cwd=cwd)

    def read(self, rel: str, cwd: Path = None) -> str:
        return ((cwd or self.main) / rel).read_bytes().decode("utf-8")

    def harvest(self, arc: str, cwd: Path) -> list:
        done = self.run("st-harvest", "--arc", arc, cwd=cwd)
        assert done.returncode == 0, done.stderr
        return done.stdout.splitlines()

    def copy(self, tmp_path: Path) -> "Story":
        """The whole scratch area copied, the worktrees re-linked to the copy. Both link files are
        rewritten by hand: `git worktree repair` (git 2.34) leaves a copied worktree's `.git` naming the
        ORIGINAL repository, whose admin folder is valid — and a test's `git switch` there then moved
        the original's worktree (measured)."""
        other = Story(tmp_path / "copy", Path(self.env["PATH"].split(os.pathsep)[0]))
        shutil.copytree(self.base, other.base, symlinks=True)
        for arc in (ALPHA, BETA):
            links = [other.tree(arc) / ".git", other.main / ".git" / "worktrees" / f"{PROJECT}-{arc}" / "gitdir"]
            for link in links:
                link.write_text(link.read_text().replace(str(self.base), str(other.base)))
        other.git("remote", "set-url", "origin", str(other.base / "remote.git"))
        assert other.git("rev-parse", "--git-common-dir", cwd=other.tree(ALPHA)) == str(other.main / ".git")
        return other


NEXT = "### next\n- go on\n\n"


def _payload(title: str, sections: str = "", checkoffs=(), outside: bool = False) -> str:
    """A handoff payload; ``outside`` an arc, the entry is the only place a Next lives."""
    front = f"checkoffs: [{', '.join(checkoffs)}]\n" if checkoffs else ""
    return (f"---\nsession_title: {title}\n{front}---\n## role: log-entry\n\n### summary\n{title}.\n\n"
            f"### what_was_done\n- worked\n\n{NEXT if outside else ''}{sections}")


def _keep_both(text: str) -> str:
    """A conflicted file with both sides kept, ours first, and the conflict markers gone."""
    return re.sub(r"<<<<<<< [^\n]*\n(.*?)=======\n(.*?)>>>>>>> [^\n]*\n", r"\1\2", text, flags=re.S)


@pytest.fixture(scope="module", params=[True, False], ids=["shared-filing", "own-files-only"])
def story(request, tmp_path_factory, st_engine) -> Story:
    shared_filing = request.param
    story = Story(tmp_path_factory.mktemp("arc-exit"), st_engine)
    story.shared_filing = shared_filing
    story.git("init", "-q", "--bare", "remote.git", cwd=story.base)
    story.git("init", "-q", "-b", "main", PROJECT, cwd=story.base)
    for rel, text in {f"{TRACK}/handoff/registry.yaml": REGISTRY, f"{TRACK}/context.md": CONTEXT,
                      SHARED_TASKS: TASKS, "README.md": README, ".gitignore": ".claude/local/\n"}.items():
        _write(story.main / rel, text)
    story.git("add", ".")
    story.git("commit", "-q", "-m", "init")
    story.git("remote", "add", "origin", str(story.base / "remote.git"))
    story.git("push", "-q", "origin", "main")
    story.git("remote", "set-head", "origin", "main")

    # 2. two arcs, two worktrees; the main checkout stays on main
    for arc in (ALPHA, BETA):
        rc, started = story.arc("start", arc, "--key", KEYS[arc], "--worktree")
        assert (rc, started["status"], started["worktree"]) == (0, "committed", str(story.tree(arc))), started
    assert story.git("branch", "--show-current") == "main"

    # 3. handoff 1 in each
    story.work(ALPHA, "alpha work 1")
    story.hand_off(ALPHA, "Alpha one", "alpha status one", own=["ZA-1 first", "ZA-2 second", "ZA-3 third"])
    story.work(BETA, "beta work 1")
    story.hand_off(BETA, "Beta one", "beta status one", own=["ZB-1 first", "ZB-2 second"])

    # 4. alpha's first PR lands; beta syncs main — and with it, alpha's task file
    story.merge(ALPHA, label="alpha, first PR")
    story.git("push", "-q", "origin", "main")
    story.merge("main", cwd=story.tree(BETA), label="beta syncs main")

    # 5. handoff 2 in each, with a harvest just before it
    story.work(BETA, "beta work 2")
    story.harvests["beta, before its second handoff"] = story.harvest(BETA, story.tree(BETA))
    story.hand_off(BETA, "Beta two", "beta status two", own=["ZB-3 third"],
                   shared=["ZB-4 general, filed by beta"] if shared_filing else (), checkoffs=["ZA-1"])
    story.work(ALPHA, "alpha work 2")
    story.harvests["alpha, before its second handoff"] = story.harvest(ALPHA, story.tree(ALPHA))
    story.hand_off(ALPHA, "Alpha two", "alpha status two", own=["ZA-4 fourth"],
                   shared=["ZA-5 general, filed by alpha"] if shared_filing else (), checkoffs=["ZA-3"])
    story.work(ALPHA, "alpha work 3")
    story.work(BETA, "beta work 3")

    # 6. both merged into main
    story.merge(ALPHA, label="alpha, second PR")
    story.merge(BETA, label="beta, its PR")
    story.git("push", "-q", "origin", "main")
    return story


# ---- the merges: loud where the design says, nowhere else ----------------------------------------

def test_only_two_arcs_filing_to_the_shared_file_conflict_and_only_there(story):
    if story.shared_filing:
        assert story.conflicts == {"beta, its PR": [SHARED_TASKS]}
    else:
        assert story.conflicts == {}


def test_the_resolved_shared_file_keeps_both_arcs_filings(story):
    shared = story.read(SHARED_TASKS)
    expected = "- [ ] T-1 Foo\n" + ("- [ ] ZA-5 general, filed by alpha\n- [ ] ZB-4 general, filed by beta\n"
                                    if story.shared_filing else "")
    assert shared == f"# Tasks\n\n<!-- ref:backlog -->\n{expected}<!-- /ref:backlog -->\n"


# ---- the merged tree ----------------------------------------------------------------------------

def _task_files(story: Story) -> list:
    return [SHARED_TASKS] + [f"{TRACK}/arcs/{arc}/tasks.md" for arc in (ALPHA, BETA)]


def test_every_entry_of_both_arcs_is_on_main_with_distinct_handles(story):
    handles = []
    for arc in (ALPHA, BETA):
        folder = story.main / TRACK / "arcs" / arc / "sessions"
        names = sorted(path.name for path in folder.iterdir())
        assert names == [f"001-{arc}-one.md", f"002-{arc}-two.md"]
        handles += [yaml.safe_load(story.read(f"{TRACK}/arcs/{arc}/sessions/{name}").split("---\n")[1])["handle"]
                    for name in names]
    assert handles == ["ZA#1", "ZA#2", "ZB#1", "ZB#2"]


def test_every_task_id_is_unique_across_every_task_file(story):
    ids = [task_id for rel in _task_files(story) for line in task_lines(story.read(rel))
           for task_id in task_ids_on(line.group(), TASK_ID)]
    assert [task_id for task_id, count in Counter(ids).items() if count > 1] == []
    expected = {"T-1", "ZA-1", "ZA-2", "ZA-3", "ZA-4", "ZB-1", "ZB-2", "ZB-3"}
    assert set(ids) == expected | ({"ZA-5", "ZB-4"} if story.shared_filing else set())


def test_every_block_marker_of_every_tracking_file_is_balanced(story):
    files = sorted(path for path in (story.main / TRACK).rglob("*.md") if "sessions" not in path.parts)
    assert len(files) == 6                                   # shared context + tasks; each arc's two
    for path in files:
        markers = Counter(block_markers(path.read_bytes().decode("utf-8")))
        opens = {marker for marker in markers if not marker.startswith("<!-- /")}
        assert opens, path
        for marker in opens:
            assert (markers[marker], markers[marker.replace("<!-- ", "<!-- /", 1)]) == (1, 1), (path, marker)
        assert sum(markers.values()) == 2 * len(opens), path


def test_each_arcs_last_replace_is_intact(story):
    for arc in (ALPHA, BETA):
        context = story.read(f"{TRACK}/arcs/{arc}/context.md")
        assert f"<!-- arc:status -->\n{arc} status two\n<!-- /arc:status -->" in context
    assert "shared status" in story.read(f"{TRACK}/context.md")


def test_the_cross_arc_checkoff_and_the_arcs_own_edits_both_survive_the_merge(story):
    assert story.read(f"{TRACK}/arcs/{ALPHA}/tasks.md").endswith(
        "<!-- arc:backlog -->\n- [x] ZA-1 first\n- [ ] ZA-2 second\n- [x] ZA-3 third\n- [ ] ZA-4 fourth\n"
        "<!-- /arc:backlog -->\n")
    assert story.read(f"{TRACK}/arcs/{BETA}/tasks.md").endswith(
        "<!-- arc:backlog -->\n- [ ] ZB-1 first\n- [ ] ZB-2 second\n- [ ] ZB-3 third\n<!-- /arc:backlog -->\n")


def test_harvest_lists_each_arcs_own_project_commits_and_no_handoff_or_arc_command(story):
    # Just before each second handoff: the work since the first — not the sync merge, not alpha's
    # commits that came with it, not the handoff or st-arc commits.
    assert story.harvests == {"beta, before its second handoff": ["beta work 2"],
                              "alpha, before its second handoff": ["alpha work 2"]}
    # After the merges, on each arc's own branch: the work since its last handoff.
    assert story.harvest(ALPHA, story.tree(ALPHA)) == ["alpha work 3"]
    assert story.harvest(BETA, story.tree(BETA)) == ["beta work 3"]
    # On the default branch the arc's work arrived as a merge's SECOND parent: harvest's first-parent,
    # no-merges listing shows none of it (a per-branch tool; reported, not papered over).
    assert story.harvest(ALPHA, story.main) == [] and story.harvest(BETA, story.main) == []


def test_list_from_the_default_branch_shows_both_arcs(story):
    rc, listed = story.arc("list", "--json")
    assert rc == 0, listed
    rows = [(row["name"], row["key"], row["status"], row["branch"], row["branch_exists"]) for row in listed["arcs"]]
    assert rows == [(ALPHA, "ZA", "open", ALPHA, True), (BETA, "ZB", "open", BETA, True)]


# ---- the refusals, each on its own copy ----------------------------------------------------------

@pytest.fixture
def after(story, tmp_path) -> Story:
    if not story.shared_filing:
        pytest.skip("the rest of the story runs once, on the shared-filing variant")
    return story.copy(tmp_path)


def test_a_colliding_key_is_refused_at_start_and_a_control_key_passes(after):
    before = after.git("for-each-ref")
    rc, refused = after.arc("start", "gamma", "--key", "GPT", "--worktree")
    assert (rc, refused["status"]) == (1, "key_error"), refused
    assert KEY_IN_TEXT in refused["reason"]
    assert after.git("for-each-ref") == before and not after.tree("gamma").exists()

    rc, control = after.arc("start", "gamma", "--key", "GMA", "--worktree")
    assert (rc, control["status"]) == (0, "committed"), control


def test_a_handoff_from_the_wrong_branch_is_refused(after):
    sections = f"## role: arc-status base: {after.base_of('arc-status', ALPHA, after.main)}\nfrom main\n"
    head = after.git("rev-parse", "HEAD")
    refused = after.stage(_payload("Wrong", sections), "--arc", ALPHA, cwd=after.main)
    assert refused["status"] == "branch_error", refused
    assert WRONG_BRANCH in refused["reason"]
    assert after.git("rev-parse", "HEAD") == head


def test_a_handoff_from_a_detached_head_is_refused(after):
    cwd = after.tree(ALPHA)
    sections = f"## role: arc-status base: {after.base_of('arc-status', ALPHA, cwd)}\ndetached\n"
    after.git("switch", "-q", "--detach", cwd=cwd)
    head = after.git("rev-parse", "HEAD", cwd=cwd)
    refused = after.stage(_payload("Detached", sections), "--arc", ALPHA, cwd=cwd)
    assert refused["status"] == "branch_error", refused
    assert DETACHED in refused["reason"]
    assert after.git("rev-parse", "HEAD", cwd=cwd) == head


# ---- the end of an arc: close after the merge-back ---------------------------------------------------

def test_close_after_the_merge_back_takes_a_bind_then_moves_the_open_tasks(after):
    """The arc is still bound to its own branch after the merge: closing on main is refused, saying to
    bind first. bind (one commit), then close (one commit) — the user's two steps."""
    rc, refused = after.arc("close", ALPHA)
    assert (rc, refused["status"]) == (1, "arc_error"), refused
    assert CLOSE_ELSEWHERE in refused["reason"]

    assert after.arc("bind", ALPHA)[1]["status"] == "committed"
    rc, closed = after.arc("close", ALPHA)

    assert (rc, closed["status"]) == (0, "committed"), closed
    assert closed["moved"] == {"count": 2, "ids": ["ZA-2", "ZA-4"], "file": "tasks.md", "role": "backlog"}
    assert after.read(f"{TRACK}/arcs/{ALPHA}/tasks.md").endswith(
        "<!-- arc:backlog -->\n- [x] ZA-1 first\n- [x] ZA-3 third\n<!-- /arc:backlog -->\n")
    assert after.read(SHARED_TASKS).endswith(
        "- [ ] ZB-4 general, filed by beta\n- [ ] ZA-2 second\n- [ ] ZA-4 fourth\n<!-- /ref:backlog -->\n")
    assert [region["role"] for region in closed["regions"]] == ["arc-status", "arc-backlog"]
    rows = {row["name"]: (row["status"], row["branch"]) for row in after.arc("list", "--json")[1]["arcs"]}
    assert rows == {ALPHA: ("closed", "main"), BETA: ("open", BETA)}
    assert after.git("log", "-2", "--format=%s").splitlines() == [
        "chore(session-arc): close alpha (ZA)", "chore(session-arc): bind alpha (ZA) to main"]


def test_after_the_close_main_takes_a_no_arc_handoff_again_and_finds_a_moved_task(after):
    after.arc("bind", ALPHA)
    refused = after.stage(_payload("Outside", outside=True), cwd=after.main)
    assert refused["status"] == "arc_error", refused                     # bound to main, still open
    assert after.arc("close", ALPHA)[1]["status"] == "committed"

    staged = after.stage(_payload("Outside", checkoffs=["ZA-2"], outside=True), cwd=after.main)
    assert staged["status"] == "stage_ok", staged
    done = json.loads(after.run("st-handoff", "--id", staged["handle"], cwd=after.main).stdout)

    assert (done["status"], done["entry"]) == ("committed", "s1"), done
    assert "- [x] ZA-2 second\n" in after.read(SHARED_TASKS)


def _close_alpha_on_main(story: Story) -> None:
    assert story.arc("bind", ALPHA)[1]["status"] == "committed"
    assert story.arc("close", ALPHA)[1]["status"] == "committed"


# ---- AB-D23: a handoff from a branch the arc has left ------------------------------------------------

def test_the_stale_worktree_of_a_closed_arc_is_refused_naming_the_ref_that_closed_it(after):
    """Pinned as a hazard at 1.8, refused since AB-D23: the arc's old branch still holds `status:
    open`, `branch: alpha`, but main holds the close and alpha's history lacks it. Promoted, the
    handoff would have minted ZA#3 on a branch the arc has left."""
    _close_alpha_on_main(after)
    cwd = after.tree(ALPHA)
    head = after.git("rev-parse", "HEAD", cwd=cwd)

    refused = after.stage_arc(ALPHA, "Stale", cwd)

    assert refused["status"] == "arc_error", refused
    assert CLOSED_ON_MAIN in refused["reason"] and MERGE_MAIN in refused["reason"]
    assert LEFTOVER in refused["reason"]
    assert "nothing was fetched" in refused["reason"]
    assert after.git("rev-parse", "HEAD", cwd=cwd) == head


def test_the_stale_worktree_of_an_arc_bound_onward_is_refused(after):
    """Bound to main, not closed: the record differs in `branch` only."""
    assert after.arc("bind", ALPHA)[1]["status"] == "committed"

    refused = after.stage_arc(ALPHA, "Stale", after.tree(ALPHA))

    assert refused["status"] == "arc_error", refused
    assert BOUND_TO_MAIN in refused["reason"] and MERGE_MAIN in refused["reason"]


def test_once_the_close_is_merged_in_the_closed_arc_guard_answers_not_the_refs(after):
    """The old branch merges main: its own record now says closed, and that refusal speaks."""
    _close_alpha_on_main(after)
    cwd = after.tree(ALPHA)
    after.merge("main", cwd=cwd)
    assert "status: closed" in after.read(ALPHA_FILE, cwd)

    refused = after.stage_arc(ALPHA, "Merged", cwd)

    assert refused["status"] == "arc_error", refused
    assert CLOSED_HERE in refused["reason"] and MOVED_ON not in refused["reason"]


def test_an_arc_reopened_by_hand_on_a_branch_holding_its_close_takes_a_handoff(after):
    """main still says closed, but its close is in this branch's history: the arc's own past."""
    _close_alpha_on_main(after)
    after.git("switch", "-q", "-c", "revive")
    after.rewrite_arc(ALPHA, after.main, "reopen alpha on revive", status="open", branch="revive")
    assert "status: closed" in after.git("show", f"main:{ALPHA_FILE}")

    staged = after.stage_arc(ALPHA, "Revived", after.main)
    assert staged["status"] == "stage_ok", staged
    done = after.promote(staged["handle"], after.main)

    assert (done["status"], done["entry"]) == ("committed", "ZA#3"), done


@pytest.fixture
def copied(story, tmp_path) -> Story:
    """A copy of the story in BOTH variants."""
    return story.copy(tmp_path)


def test_after_a_bind_the_older_records_on_the_branches_it_left_refuse_nothing(copied):
    """The false-alarm control, in both variants. After `bind` on main, alpha's own branch and beta —
    which synced main before the bind — still say `branch: alpha`, but each last wrote that file in a
    commit main holds. beta has moved on since (a commit main lacks): what is asked about is the
    record's last change, not the ref's tip."""
    assert copied.arc("bind", ALPHA)[1]["status"] == "committed"
    copied.work(BETA, "beta work 4")
    for ref in (ALPHA, BETA):
        assert "branch: alpha" in copied.git("show", f"{ref}:{ALPHA_FILE}")
    assert copied.git("rev-list", "--count", f"main..{BETA}") == "1"

    staged = copied.stage_arc(ALPHA, "On main", copied.main)
    assert staged["status"] == "stage_ok", staged
    done = copied.promote(staged["handle"], copied.main)

    assert (done["status"], done["entry"]) == ("committed", "ZA#3"), done


def test_news_on_a_remote_counts_only_once_it_is_fetched(after):
    """Another clone closes alpha on alpha itself and pushes: the record differs in `status` only.
    Nothing is fetched by the handoff — until `git fetch`, the checkout cannot know."""
    alpha = after.tree(ALPHA)
    after.git("push", "-q", "origin", ALPHA, cwd=alpha)
    elsewhere = after.base / "elsewhere"
    after.git("clone", "-q", "-b", ALPHA, str(after.base / "remote.git"), str(elsewhere), cwd=after.base)
    rc, closed = after.arc("close", ALPHA, cwd=elsewhere)
    assert (rc, closed["status"]) == (0, "committed"), closed
    after.git("push", "-q", "origin", ALPHA, cwd=elsewhere)

    staged = after.stage_arc(ALPHA, "Before the fetch", alpha)
    assert staged["status"] == "stage_ok", staged
    after.abort(staged["handle"], alpha)
    after.git("fetch", "-q", "origin", cwd=alpha)
    refused = after.stage_arc(ALPHA, "After the fetch", alpha)

    assert refused["status"] == "arc_error", refused
    assert CLOSED_ON_ORIGIN in refused["reason"] and "Merge `origin/alpha` into this branch" in refused["reason"]


def test_a_run_staged_before_the_close_landed_is_refused_at_promote_and_waits(after):
    cwd = after.tree(ALPHA)
    staged = after.stage_arc(ALPHA, "Staged early", cwd)
    assert staged["status"] == "stage_ok", staged
    _close_alpha_on_main(after)
    head = after.git("rev-parse", "HEAD", cwd=cwd)

    refused = after.promote(staged["handle"], cwd)

    assert refused["status"] == "arc_error", refused
    assert CLOSED_ON_MAIN in refused["reason"]
    assert refused["run_dir"].endswith("-pending") and Path(refused["run_dir"]).is_dir()
    assert after.git("rev-parse", "HEAD", cwd=cwd) == head


def test_an_amend_from_the_stale_worktree_is_refused_too(after):
    cwd = after.tree(ALPHA)
    amend = "---\ncheckoffs: [ZA-2]\n---\n"
    control = after.stage(amend, "--amend", "--arc", ALPHA, cwd=cwd)
    assert control["status"] == "stage_ok", control
    after.abort(control["handle"], cwd)
    _close_alpha_on_main(after)

    refused = after.stage(amend, "--amend", "--arc", ALPHA, cwd=cwd)

    assert refused["status"] == "arc_error", refused
    assert CLOSED_ON_MAIN in refused["reason"]


@pytest.mark.parametrize("field, value", [("title", "Renamed elsewhere"), ("phase", "later"),
                                          ("last_handoff_head", "0" * 40)],
                         ids=["title", "phase", "last-handoff-head"])
def test_news_that_changes_neither_status_nor_branch_refuses_nothing(after, field, value):
    after.git("switch", "-q", "-c", "elsewhere", ALPHA)
    after.rewrite_arc(ALPHA, after.main, f"alpha's {field}, elsewhere", **{field: value})
    after.git("switch", "-q", "main")
    assert after.git("rev-list", "--count", f"{ALPHA}..elsewhere") == "1"

    staged = after.stage_arc(ALPHA, "Unmoved", after.tree(ALPHA))

    assert staged["status"] == "stage_ok", staged


def test_a_record_of_the_arc_that_cannot_be_read_on_another_ref_refuses_nothing(after):
    """A bind or close writes every record it moves an arc with, so one that cannot be read is
    hand-made — and a junk ref must not block the arc's handoffs. `st-arc list` reports it."""
    after.git("switch", "-q", "-c", "junk", ALPHA)
    _write(after.main / ALPHA_FILE, "key: [never closed\n")
    after.git("commit", "-q", "-am", "break alpha's record")
    after.git("switch", "-q", "main")
    listed = after.arc("list", "--json")[1]
    assert [(item["name"], item["seen"]) for item in listed["unreadable"]] == [(ALPHA, ["refs/heads/junk"])]

    staged = after.stage_arc(ALPHA, "Unbothered", after.tree(ALPHA))

    assert staged["status"] == "stage_ok", staged


# ---- T-154 (a): `close` and `bind` make the handoff's check ------------------------------------------

def test_close_on_the_stale_branch_of_an_arc_closed_elsewhere_is_refused_and_commits_nothing(after):
    """The arc's old worktree still says `open`, `branch: alpha` — its own record passes every other
    guard of `close`. Committed, it moved tasks main had already moved, and the merge back conflicted."""
    _close_alpha_on_main(after)
    cwd = after.tree(ALPHA)
    head = after.git("rev-parse", "HEAD", cwd=cwd)

    rc, refused = after.arc("close", ALPHA, cwd=cwd)

    assert (rc, refused["status"]) == (1, "arc_error"), refused
    assert CLOSED_ON_MAIN in refused["reason"] and MERGE_MAIN in refused["reason"]
    assert CLOSE_WOULD in refused["reason"] and "nothing was fetched" in refused["reason"]
    assert LEFTOVER in refused["reason"]
    assert after.git("rev-parse", "HEAD", cwd=cwd) == head
    assert after.git("status", "--porcelain", "--untracked-files=no", cwd=cwd) == ""


def test_close_on_the_stale_branch_of_an_arc_bound_onward_is_refused(after):
    assert after.arc("bind", ALPHA)[1]["status"] == "committed"

    rc, refused = after.arc("close", ALPHA, cwd=after.tree(ALPHA))

    assert (rc, refused["status"]) == (1, "arc_error"), refused
    assert BOUND_TO_MAIN in refused["reason"] and CLOSE_WOULD in refused["reason"]


def test_bind_on_a_branch_that_lacks_the_bind_made_elsewhere_is_refused_and_commits_nothing(after):
    """`side` leaves main one commit before main's bind: its record still says `branch: alpha`, alpha
    holds nothing `side` lacks, and so every other guard of `bind` passes. Bound there too, two
    branches would each say the arc is theirs."""
    assert after.arc("bind", ALPHA)[1]["status"] == "committed"
    after.git("switch", "-q", "-c", "side", "main~1")
    assert "branch: alpha" in after.read(ALPHA_FILE)
    assert after.git("rev-list", "--count", f"side..{ALPHA}") == "0"
    head = after.git("rev-parse", "HEAD")

    rc, refused = after.arc("bind", ALPHA)

    assert (rc, refused["status"]) == (1, "arc_error"), refused
    assert BOUND_TO_MAIN in refused["reason"] and MERGE_MAIN in refused["reason"]
    assert BIND_WOULD in refused["reason"] and LEFTOVER in refused["reason"]
    assert after.git("rev-parse", "HEAD") == head


def test_bind_after_merging_the_bind_made_elsewhere_moves_the_arc_on(after):
    """The control: with main's bind in its history, `side` binds — main's record is its own past."""
    assert after.arc("bind", ALPHA)[1]["status"] == "committed"
    after.git("switch", "-q", "-c", "side", "main~1")
    after.merge("main")
    assert "branch: main" in after.read(ALPHA_FILE)

    rc, bound = after.arc("bind", ALPHA)

    assert (rc, bound["status"]) == (0, "committed"), bound
    assert "branch: side" in after.read(ALPHA_FILE)


def test_bind_where_the_arc_is_already_bound_is_unchanged_whatever_other_refs_say(after):
    """`unchanged` writes nothing, so it asks nothing of the other refs: the next handoff does."""
    _close_alpha_on_main(after)

    rc, same = after.arc("bind", ALPHA, cwd=after.tree(ALPHA))

    assert (rc, same["status"]) == (0, "unchanged"), same
