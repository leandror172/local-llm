"""`st-harvest --arc NAME`: the commits since the arc's recorded boundary (session-arcs step 1.6;
ARC-D2, AB-D1, AB-D19 (5)).

The boundary is `last_handoff_head` in the arc's `arc.yaml` — the commit the last handoff was made
ON TOP OF. So the range `<sha>..HEAD` holds that handoff's own commit, and the rule that drops it is
"touches only files a handoff writes", never its subject (ARC-D2: no dependence on commit wording).
Those files are the register's own: a shared role's file, and anything under the layout's `arcs/`
or `sessions/` folders. NOT the whole tracking root (AB-D20 (6)): at the default root that is
`.claude/`, which also holds hooks, tools, skills and the index — measured, 159 commits of real work
across five repositories touch nothing else.

When the recorded commit is not an ancestor of HEAD (a rebase, a squash) or is not recorded at all,
harvest says so on stderr and falls back to the legacy boundary — the newest handoff commit by
subject — and then to the last 20, as without `--arc`.

Without `--arc` nothing changes: tests/test_harvest_golden.py pins that.

Self-contained on purpose — the mutation tool copies one test file plus conftest.py.
"""

import io
import subprocess
from pathlib import Path

import pytest

from sessiontracking.handoff import harvest, schema2

REGISTRY = ("version: 2\n{layout}roles:\n  status:\n    scope: arc\n    file: {arcs}/{{arc}}/context.md\n"
            "  current-status:\n    scope: shared\n    file: context.md\n")
ARC = "oficina-p3"
HANDOFF = "chore(session-handoff): session "


class Repo:
    def __init__(self, tmp_path: Path, *, arcs: str = "arcs", version: int = 2):
        self.root = tmp_path / "repo"
        self.tracking = self.root / ".claude"
        self.arc_dir = self.tracking / arcs / ARC
        (self.tracking / "handoff").mkdir(parents=True)
        self.arc_dir.mkdir(parents=True)
        layout = "" if arcs == "arcs" else f"layout:\n  arcs: {arcs}\n"
        text = REGISTRY.format(layout=layout, arcs=arcs) if version == 2 else "version: 1\nroles: {}\n"
        (self.tracking / "handoff" / "registry.yaml").write_text(text)
        (self.root / "code.txt").write_text("0\n")
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.email", "t@t")
        self.git("config", "user.name", "t")
        self.record(None)
        self.commit("init", ".claude", "code.txt")
        self.git("checkout", "-q", "-b", "feat/p3")
        self.tick = 0

    def git(self, *args: str) -> str:
        done = subprocess.run(["git", *args], cwd=self.root, capture_output=True, encoding="utf-8")
        assert done.returncode == 0, f"git {' '.join(args)}: {done.stderr}"
        return done.stdout.strip()

    def commit(self, subject: str, *paths: str) -> str:
        self.git("add", "--", *paths)
        self.git("commit", "-q", "-m", subject)
        return self.git("rev-parse", "HEAD")

    def code(self, subject: str, file: str = "code.txt") -> str:
        """A commit of the arc's work: it touches a project file."""
        self.tick += 1
        (self.root / file).write_text(f"{self.tick}\n")
        return self.commit(subject, file)

    def record(self, head) -> None:
        line = f"last_handoff_head: {head}\n" if head else ""
        (self.arc_dir / "arc.yaml").write_text(
            f"key: P3\nstatus: open\nbranch: feat/p3\ncreated: 2026-12-01\n{line}")

    def hand_off(self, subject: str = "whatever a handoff is called by then") -> str:
        """What a schema-2 handoff commits: the boundary it was made on top of, tracking files only."""
        self.record(self.git("rev-parse", "HEAD"))
        return self.commit(subject, ".claude")

    def harvest(self, *args: str):
        out, err = io.StringIO(), io.StringIO()
        rc = harvest.main(["--repo-root", str(self.root), *args], out=out, err=err)
        return rc, out.getvalue().splitlines(), err.getvalue()


# ---- the recorded boundary -----------------------------------------------------------------------

def test_an_arcs_harvest_is_the_work_since_its_last_handoff_newest_first(tmp_path):
    repo = Repo(tmp_path)
    repo.code("before the handoff")
    repo.hand_off()
    repo.code("first after")
    repo.code("second after")

    rc, subjects, err = repo.harvest("--arc", ARC)

    assert (rc, err) == (0, "")
    assert subjects == ["second after", "first after"]      # neither the handoff nor what it credited


def test_the_boundary_does_not_depend_on_what_any_commit_is_called(tmp_path):
    """The handoff's commit is dropped because it touches only tracking files — and a commit of WORK
    that happens to be called like a handoff is still work."""
    repo = Repo(tmp_path)
    repo.hand_off("a subject no pattern would match")
    repo.code(f"{HANDOFF}P3#1 — a title, but this commit changes code")

    rc, subjects, _ = repo.harvest("--arc", ARC)

    assert subjects == [f"{HANDOFF}P3#1 — a title, but this commit changes code"]


def test_only_a_commit_that_touches_nothing_else_is_dropped(tmp_path):
    repo = Repo(tmp_path)
    repo.hand_off()
    (repo.arc_dir / "notes.md").write_text("a hand edit to a tracking file\n")
    repo.commit("tracking only: dropped", ".claude")
    (repo.arc_dir / "notes.md").write_text("again\n")
    (repo.root / "code.txt").write_text("both\n")
    repo.commit("tracking and code: kept", ".claude", "code.txt")
    repo.git("commit", "-q", "--allow-empty", "-m", "touches nothing: kept")
    (repo.root / ".claudette.txt").write_text("a name that only STARTS like the tracking root\n")
    repo.commit("beside the tracking root: kept", ".claudette.txt")

    _, subjects, _ = repo.harvest("--arc", ARC)

    assert subjects == ["beside the tracking root: kept", "touches nothing: kept", "tracking and code: kept"]


def _only(repo: Repo, path: str, subject: str) -> None:
    """A commit that changes exactly one file under the tracking root."""
    target = repo.tracking / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(target.read_text() + "# changed\n" if target.exists() else "new\n")
    repo.commit(subject, f".claude/{path}")


WRITTEN_BY_A_HANDOFF = ["context.md", "sessions/001-a-no-arc-entry.md", "sessions/LATEST",
                        f"arcs/{ARC}/context.md", f"arcs/{ARC}/sessions/001-an-entry.md", "arcs/another/arc.yaml"]
NOT_WRITTEN_BY_A_HANDOFF = ["hooks/guard.py", "tools/resume.sh", "index.md", "handoff/registry.yaml",
                            "context.md.bak", "contexts/notes.md", "sessions.md", "arcs.md",
                            "arcs-old/notes.md", "sessions-2025/001-x.md"]


def test_only_what_a_handoff_writes_is_dropped_not_everything_under_the_tracking_root(tmp_path):
    """At the default root the tracking root is `.claude/` — and a hook, a tool, the index or the
    register itself changing is WORK. The second half of each list: names that only START like a
    handoff's file or folder."""
    repo = Repo(tmp_path)
    repo.hand_off()
    for path in WRITTEN_BY_A_HANDOFF:
        _only(repo, path, f"dropped: {path}")
    for path in NOT_WRITTEN_BY_A_HANDOFF:
        _only(repo, path, f"kept: {path}")

    rc, subjects, err = repo.harvest("--arc", ARC)

    assert (rc, err) == (0, "")
    assert subjects == [f"kept: {path}" for path in reversed(NOT_WRITTEN_BY_A_HANDOFF)]


def test_the_folders_dropped_are_the_layouts_not_the_default_names(tmp_path):
    repo = Repo(tmp_path, arcs="work")
    repo.hand_off()
    _only(repo, "work/another/arc.yaml", "dropped: the layout's arcs folder")
    _only(repo, "arcs/notes.md", "kept: a folder merely called arcs")

    _, subjects, _ = repo.harvest("--arc", ARC)

    assert subjects == ["kept: a folder merely called arcs"]


def test_what_a_merge_brought_in_is_not_the_arcs_work(tmp_path):
    """AB-D1's listing, kept: first parents only, no merges. And hazard #3, fixed: a NEWER foreign
    handoff arriving through the merge is not the boundary — the arc's own record is."""
    repo = Repo(tmp_path)
    repo.hand_off()
    repo.code("the arc, before the merge")
    repo.git("checkout", "-q", "main")
    repo.code("someone else's work on main", "other.txt")
    (repo.tracking / "sessions-note.md").write_text("main's own handoff\n")
    repo.commit(f"{HANDOFF}s9 — a no-arc handoff on main", ".claude")
    repo.git("checkout", "-q", "feat/p3")
    repo.git("merge", "-q", "--no-ff", "-m", "merge main into the arc", "main")
    repo.code("the arc, after the merge")

    _, subjects, err = repo.harvest("--arc", ARC)

    assert err == ""
    assert subjects == ["the arc, after the merge", "the arc, before the merge"]


def test_harvest_finds_the_arc_where_the_registers_layout_puts_it(tmp_path):
    repo = Repo(tmp_path, arcs="work")
    repo.hand_off()
    repo.code("after")
    rc, subjects, err = repo.harvest("--arc", ARC)
    assert (rc, subjects, err) == (0, ["after"], "")


def test_an_arc_is_found_from_a_subfolder_with_no_repo_root(tmp_path, monkeypatch):
    """Sessions run their commands from wherever they are. Resolved against the cwd, the register
    would be looked for under the subfolder and reported missing — a refusal that names the wrong
    cause."""
    repo = Repo(tmp_path)
    repo.hand_off()
    repo.code("after")
    (repo.root / "src" / "deep").mkdir(parents=True)
    monkeypatch.chdir(repo.root / "src" / "deep")
    out, err = io.StringIO(), io.StringIO()

    assert harvest.main(["--arc", ARC], out=out, err=err) == 0

    assert (out.getvalue(), err.getvalue()) == ("after\n", "")


def test_outside_any_repository_an_arc_harvest_says_so(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    out, err = io.StringIO(), io.StringIO()
    assert harvest.main(["--arc", ARC], out=out, err=err) == 2
    # git's own words: "st-harvest: " alone is also how a MISSING REGISTER is reported, which is
    # what this folder would get if it were taken for a project root.
    assert out.getvalue() == "" and err.getvalue().startswith("st-harvest: ")
    assert "not a git repository" in err.getvalue()


# ---- when the record cannot be used ----------------------------------------------------------------

def test_a_boundary_that_is_no_longer_an_ancestor_falls_back_and_says_so(tmp_path):
    """After a rebase the recorded commit still EXISTS, and `git log <sha>..HEAD` does not fail — it
    lists everything reachable from HEAD and not from the old commit, crediting it all again."""
    repo = Repo(tmp_path)
    repo.code("old history")
    repo.hand_off()
    recorded = repo.git("rev-parse", "HEAD~1")
    # Rewrite history from the root: the recorded commit is left on no branch.
    repo.git("checkout", "-q", "--orphan", "rewritten")
    repo.commit(f"{HANDOFF}P3#1 — the same handoff, rewritten", ".claude", "code.txt")
    repo.code("after the rewrite")

    rc, subjects, err = repo.harvest("--arc", ARC)

    assert rc == 0
    assert subjects == ["after the rewrite"]                # the legacy boundary: the newest handoff subject
    assert recorded in err and ARC in err and "not an ancestor" in err
    assert harvest.FALLBACK_NOTE not in err


def test_with_no_legacy_boundary_either_it_is_the_last_twenty_and_both_notes(tmp_path):
    repo = Repo(tmp_path)
    repo.hand_off("no handoff subject anywhere")
    repo.git("checkout", "-q", "--orphan", "rewritten")
    repo.commit("rewritten root", ".claude", "code.txt")
    repo.code("after the rewrite")

    rc, subjects, err = repo.harvest("--arc", ARC)

    assert (rc, subjects) == (0, ["after the rewrite", "rewritten root"])
    assert "not an ancestor" in err and harvest.FALLBACK_NOTE in err


def test_a_recorded_commit_this_clone_does_not_have_falls_back_the_same_way(tmp_path):
    repo = Repo(tmp_path)
    repo.record("0123456789abcdef0123456789abcdef01234567")
    repo.commit(f"{HANDOFF}P3#1 — recorded on another machine", ".claude")
    repo.code("after")

    rc, subjects, err = repo.harvest("--arc", ARC)

    assert (rc, subjects) == (0, ["after"])
    assert "not an ancestor" in err


def test_an_arc_that_has_never_handed_off_uses_the_legacy_boundary_and_says_so(tmp_path):
    repo = Repo(tmp_path)
    repo.code(f"{HANDOFF}141 — the last legacy handoff")
    repo.code("the arc's first work")

    rc, subjects, err = repo.harvest("--arc", ARC)

    assert (rc, subjects) == (0, ["the arc's first work"])
    assert ARC in err and "no handoff" in err


# ---- an amend on the legacy boundary (AB-D21 (6)) ---------------------------------------------------
# Outside an arc, and on `--arc`'s fallback, the boundary is the newest handoff SUBJECT. A schema-2
# handoff and its amend both carry a `Handoff-Run` trailer; what tells them apart is that the amend
# repeats a handle an older handoff minted. The subjects come from schema2's own `_commit_message`.

def _handoff_commit(repo: Repo, entry: str, title: str, run: str) -> None:
    """A schema-2 handoff's (or amend's) commit as the engine words it: it changes a tracking file."""
    _only(repo, "context.md", schema2._commit_message(entry, title, run))


def test_without_an_arc_work_between_a_handoff_and_its_amend_is_still_listed(tmp_path):
    repo = Repo(tmp_path)
    _handoff_commit(repo, "s143", "A session", "handoff-1")
    repo.code("work between the handoff and the amend")
    _handoff_commit(repo, "s143", schema2.AMEND_TITLE, "handoff-2")
    repo.code("work after the amend")

    assert repo.harvest() == (0, ["work after the amend", "work between the handoff and the amend"], "")


def test_on_the_arcs_fallback_work_between_a_handoff_and_its_amend_is_still_listed(tmp_path):
    repo = Repo(tmp_path)
    repo.record("0123456789abcdef0123456789abcdef01234567")       # recorded on another machine
    repo.commit("an arc.yaml this clone cannot follow", ".claude")
    _handoff_commit(repo, "P3#1", "A session", "handoff-1")
    repo.code("work between the handoff and the amend")
    _handoff_commit(repo, "P3#1", schema2.AMEND_TITLE, "handoff-2")
    repo.code("work after the amend")

    rc, subjects, err = repo.harvest("--arc", ARC)

    assert (rc, subjects) == (0, ["work after the amend", "work between the handoff and the amend"])
    assert "not an ancestor" in err


# ---- refusals ---------------------------------------------------------------------------------------

def test_an_arc_under_schema_1_is_refused(tmp_path):
    repo = Repo(tmp_path, version=1)
    rc, subjects, err = repo.harvest("--arc", ARC)
    assert (rc, subjects) == (2, []) and "schema 2" in err and err.startswith("st-harvest: ")


@pytest.mark.parametrize("arc, names", [("no-such-arc", "arc.yaml"), ("a/b", "arc name")], ids=["unknown", "two-segments"])
def test_an_arc_that_is_not_there_is_refused_and_named(tmp_path, arc, names):
    repo = Repo(tmp_path)
    rc, subjects, err = repo.harvest("--arc", arc)
    assert (rc, subjects) == (2, []) and names in err


def test_without_an_arc_a_schema_2_repository_harvests_as_every_repository_does(tmp_path):
    """No register is read; the newest handoff by SUBJECT is the boundary."""
    repo = Repo(tmp_path)
    (repo.tracking / "handoff" / "registry.yaml").write_text("not: [valid")      # never opened
    repo.code(f"{HANDOFF}s3 — a no-arc handoff")
    repo.code("after")
    rc, subjects, err = repo.harvest()
    assert (rc, subjects, err) == (0, ["after"], "")
