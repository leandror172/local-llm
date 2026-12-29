"""The split dry run (the Phase 2 Exit's measurement; `tests/split_dryrun.py`).

The tool renders a schema-1 repository's tracking files into a SCRATCH schema-2 repository — through
the real launchers — and counts, in `st-resume`'s OUTPUT, the reading-guide rows each arc's summary
shows. Its most important property is that it FAILS CLOSED: a row with no ruled home is refused, and
so is a ruling that matches no row — October's 23 rows became 25 with nothing to say so.

Here the source is SYNTHETIC: a schema-1 register, a five-row guide, a status region with three
digests, a Next, a watch-list bullet and an environment bullet; three arcs with fixture keys (`ZA`,
`ZB`, `ZC` — never a live key, `test_live_key_examples.py`). The engine is `conftest.st_engine`
(launchers over this tree's src/), handed to the tool as a parameter. The tool pins PATH and cwd in
every subprocess it runs; this file runs none of its own.

One full run is shared by the read-only tests (`the_run`, module scope): each run waits for the clock
to pass a second between handoffs, so a run costs seconds.
"""

import copy
import io
import re
import shutil
import sys
from pathlib import Path

import pytest
import yaml

import split_dryrun
from split_dryrun import NO_ARC, cut_sections

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="git not available")

# ---- the synthetic source --------------------------------------------------------------------------

REGISTRY_V1 = """\
version: 1
roles:
  log-entry:
    file: .claude/session-log.md
    locator: {type: structural, pattern: '^---$', occurrence: 1, position: after}
    write_mode: prepend
  current-status:
    file: .claude/session-context.md
    locator: {type: ref_block, key: current-status}
    write_mode: replace
  active-decisions:
    file: .claude/session-context.md
    locator: {type: ref_block, key: active-decisions}
    write_mode: replace
  user-prefs:
    file: .claude/session-context.md
    locator: {type: ref_block, key: user-prefs}
    write_mode: replace
  reading-guide:
    file: .claude/session-context.md
    locator: {type: ref_block, key: session-reading-guide}
    write_mode: replace
  quick-pointers:
    file: .claude/session-context.md
    locator: {type: ref_block, key: quick-pointers}
    write_mode: nomodel
  tasks-append:
    file: .claude/tasks.md
    locator: {type: ref_block, key: deferred-infra}
    write_mode: append
"""
ALPHA_ROW = "| **Alpha work — the arc's own row** | `a.md` | one |"
ALPHA_DEV_ROW = "| **Developing alpha ⚑ — its second row** | `a2.md` | two |"
BETA_ROW = "| **Beta work** | `b.md` | three |"
SHARED_ROWS = ("| **Shared lesson one** | `s1.md` | four |", "| **Shared lesson two** | `s2.md` | five |")
GUIDE = "\n".join(("| Task | Read first | Notes |", "|------|-----------|-------|",
                   ALPHA_ROW, ALPHA_DEV_ROW, BETA_ROW, *SHARED_ROWS))
STATUS = """\
- **Session 1** (2026-01-01) — the first digest.
- **Session 2** (2026-01-02) — the second digest,
  continued on an indented line.
- **Session 3** (2026-01-03) — the third digest.
- **Open deferred tasks:** T-1 still matters.
- **Next:** the next thing, written twice today.
- **Environment:** a scratch machine."""
CONTEXT = f"""\
# Session context

<!-- ref:user-prefs -->
- **Style:** terse
<!-- /ref:user-prefs -->

<!-- ref:current-status -->
{STATUS}
<!-- /ref:current-status -->

<!-- ref:quick-pointers -->
- `README.md` — start here
<!-- /ref:quick-pointers -->

<!-- ref:active-decisions -->
- **Decide once.** Then keep it.
<!-- /ref:active-decisions -->

<!-- ref:session-reading-guide -->
{GUIDE}
<!-- /ref:session-reading-guide -->
"""
TASKS = "# Tasks\n\n<!-- ref:deferred-infra -->\n- [ ] T-1 a shared task\n- [ ] T-2 another\n<!-- /ref:deferred-infra -->\n"
LOG = """\
# Session Log

**Current Session:** 3

---

## 2026-01-03 - Session 3: Third

### Context

- worked

### Next

- the next thing
- and the one after it

---
"""
RESUME_V1 = """\
version: 1
steps:
  - kind: region
    role: current-status
    title: "-- status --"
  - kind: region
    role: reading-guide
    title: "-- guide --"
"""

# ---- the synthetic table ---------------------------------------------------------------------------

ALPHA, BETA, OTHER = "alpha", "beta", "other"
TABLE = {
    "version": 1,
    "arcs": {
        ALPHA: {"key": "ZA", "entries_from_sessions": [1]},
        BETA: {"key": "ZB", "entries_from_sessions": [2, 3], "next_from_log": True},
        OTHER: {"key": "ZC", "entries_from_sessions": []},
    },
    "reading_guide": [
        {"match": "Alpha work", "home": ALPHA, "group": "arc"},
        {"match": "Developing alpha", "home": ALPHA, "group": "developing-alpha"},
        {"match": "Beta work", "home": BETA},
        {"match": "Shared lesson one", "home": "shared"},
        {"match": "Shared lesson two", "home": "shared"},
    ],
    "status": [
        {"label": "Session", "to": "digest"},
        {"label": "Open deferred tasks", "to": "shared-watch-list"},
        {"label": "Next", "to": "dropped"},
        {"label": "Environment", "to": "shared-status"},
    ],
    "expected_rows": {
        ALPHA: {"arc": 1, "developing-alpha": 1, "shared": 2},
        BETA: {"arc": 1, "shared": 2},
        OTHER: {"shared": 2},
        NO_ARC: {"shared": 2},
    },
}

GUIDE_TITLES = ("── Pre-session reading guide (shared) ──", "── Pre-session reading guide (this arc) ──")


# ---- the vocabulary --------------------------------------------------------------------------------

def a_source(where: Path, *, guide: str = GUIDE, status: str = STATUS) -> Path:
    """A plain directory (not a git repository) holding schema-1 tracking files."""
    track = where / ".claude"
    files = {
        track / "handoff" / "registry.yaml": REGISTRY_V1,
        track / "session-context.md": CONTEXT.replace(GUIDE, guide).replace(STATUS, status),
        track / "tasks.md": TASKS,
        track / "session-log.md": LOG,
        track / "resume.yaml": RESUME_V1,
    }
    for path, text in files.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode("utf-8"))
    return where


def a_table(where: Path, table: dict = None) -> Path:
    path = where / "split.yaml"
    path.write_text(yaml.safe_dump(table or TABLE, allow_unicode=True, sort_keys=False), encoding="utf-8")
    return path


def the_table_with(change) -> dict:
    """``TABLE`` as ``change`` leaves it (``change`` mutates a deep copy)."""
    table = copy.deepcopy(TABLE)
    change(table)
    return table


def snapshot(tree: Path) -> dict:
    return {path.relative_to(tree): path.read_bytes() for path in sorted(tree.rglob("*")) if path.is_file()}


def dry_run_cli(engine: Path, *argv) -> tuple:
    """``(exit code, stdout, stderr)`` of the tool's ``main`` with ``engine``'s launchers."""
    out, err = io.StringIO(), io.StringIO()
    code = split_dryrun.main(list(map(str, argv)), engine=engine, out=out, err=err)
    return code, out.getvalue(), err.getvalue()


def refused(engine: Path, tmp_path: Path, table: dict, *, guide: str = GUIDE, status: str = STATUS) -> str:
    """The refusal's words, asserting the run exits 2 and builds nothing."""
    source = a_source(tmp_path / "source", guide=guide, status=status)
    scratch = tmp_path / "scratch"
    code, out, err = dry_run_cli(engine, "--split", a_table(tmp_path, table), "--source", source, "--keep", scratch)
    assert code == 2, out + err
    assert not scratch.exists() or not any(scratch.iterdir())
    return err


@pytest.fixture(scope="module")
def the_run(st_engine, tmp_path_factory):
    """One full dry run of the synthetic source, its source snapshotted before and after."""
    base = tmp_path_factory.mktemp("split-dryrun")
    source = a_source(base / "source")
    before = snapshot(source)
    result = split_dryrun.dry_run(a_table(base), source, engine=st_engine, keep=base / "scratch")
    return result, before, snapshot(source)


# ---- what each summary shows -----------------------------------------------------------------------

def test_each_arcs_summary_shows_its_own_rows_and_the_shared_ones(the_run):
    result, _, _ = the_run

    assert result.on_its_branch(ALPHA).counts() == {"arc": 1, "developing-alpha": 1, "shared": 2}
    assert result.on_its_branch(BETA).counts() == {"arc": 1, "shared": 2}
    assert result.on_its_branch(OTHER).counts() == {"shared": 2}
    assert result.without_an_arc().counts() == {"shared": 2}
    assert result.exit_code == 0, result.report


def test_an_arc_shows_the_same_rows_from_its_own_branch_and_from_main(the_run):
    result, _, _ = the_run

    for arc in (ALPHA, BETA, OTHER):
        assert result.from_main(arc).rows == result.on_its_branch(arc).rows, arc
    assert "read from refs/heads/alpha" in result.from_main(ALPHA).output  # the control: main does not hold it


def test_the_newest_sessions_are_listed_in_session_order(the_run):
    """Each digest is one handoff, written in ascending session number; the view sorts by a timestamp
    cut to the second, so the run waits past each second — or the order would be arbitrary."""
    result, _, _ = the_run

    listed = [line for line in result.without_an_arc().output.splitlines() if re.match(r"- \d{4}-\d\d-\d\d Z", line)]
    assert [line.split()[2] for line in listed] == ["ZB#2", "ZB#1", "ZA#1"]
    assert "the second digest, continued on an indented line." in listed[1]


def last_session(run) -> tuple:
    """The lines of a summary's `── Last session ──` section, its title included."""
    (section,) = [section for section in run.sections if section.title == "── Last session ──"]
    return section.lines


def test_the_arcs_next_comes_from_the_session_log_and_shows_under_its_last_session(the_run):
    """`log_next` names the arc's Next region: the Next is inside `Last session`, under the newest
    entry's heading, read from the arc's branch too — and there is no separate Next step."""
    result, _, _ = the_run

    for beta in (result.on_its_branch(BETA), result.from_main(BETA)):
        lines = last_session(beta)
        assert re.fullmatch(r"## \d{4}-\d\d-\d\d - ZB#2: .+", lines[1]), lines
        assert lines[2:] == ("### Next", "- the next thing", "- and the one after it", ""), lines
    alpha = last_session(result.on_its_branch(ALPHA))
    assert len(alpha) == 3 and alpha[1].startswith("## ") and alpha[2] == "", alpha  # its Next is empty: no Next line
    assert not any("Next (this arc)" in run.output for run in result.runs)


def test_the_report_names_the_engine_the_launchers_import(the_run):
    result, _, _ = the_run

    assert f"launchers import sessiontracking from {result.engine}" in result.report


def test_the_engine_is_read_from_the_launchers_not_assumed(tmp_path):
    """Launchers over a COPY of src/: the tool must name the copy, which it does not itself import."""
    copy_of_src = tmp_path / "copy" / "src"
    shutil.copytree(Path(split_dryrun._SRC), copy_of_src, ignore=shutil.ignore_patterns("__pycache__"))
    engine = tmp_path / "bin"
    engine.mkdir()
    launcher = engine / "st-resume"
    launcher.write_text(f"#!/bin/sh\nexec env PYTHONPATH='{copy_of_src}' '{sys.executable}' -m sessiontracking.resume.cli \"$@\"\n")
    launcher.chmod(0o755)

    assert split_dryrun.engine_imported(engine, tmp_path) == str(copy_of_src / "sessiontracking" / "__init__.py")


def test_every_runs_sections_add_up_to_its_bytes(the_run):
    result, _, _ = the_run

    for run in (*result.runs, result.baseline):
        assert sum(section.byte_count for section in run.sections) == len(run.output.encode("utf-8"))
    assert "── Pre-session reading guide (this arc) ──" in [section.title for section in result.on_its_branch(ALPHA).sections]


def test_the_source_is_byte_identical_after_a_run(the_run):
    _, before, after = the_run

    assert before == after and before  # the control: the snapshot is not empty


# ---- the counts are the output's -------------------------------------------------------------------

def test_moving_one_row_from_one_arc_to_another_changes_both_arcs_counts(st_engine, tmp_path):
    """The control: had the counts come from anything but the summaries, the table could not move them."""
    moved = the_table_with(lambda table: table["reading_guide"][1].update(home=BETA))
    code, out, err = dry_run_cli(st_engine, "--split", a_table(tmp_path, moved),
                                 "--source", a_source(tmp_path / "source"), "--keep", tmp_path / "scratch")

    assert code == 1, out + err
    assert "MISMATCH alpha (on its branch): developing-alpha expected 1, found 0" in out
    assert "MISMATCH beta (on its branch): developing-alpha expected 0, found 1" in out


def test_a_wrong_expected_count_exits_1_naming_the_view_and_the_group(st_engine, tmp_path):
    wrong = the_table_with(lambda table: table["expected_rows"][NO_ARC].update(shared=3))
    code, out, err = dry_run_cli(st_engine, "--split", a_table(tmp_path, wrong),
                                 "--source", a_source(tmp_path / "source"), "--keep", tmp_path / "scratch")

    assert code == 1, out + err
    assert "MISMATCH no-arc (on main): shared expected 3, found 2" in out
    assert out.count("MISMATCH") == 1


# ---- the refusals, in their own words --------------------------------------------------------------

def test_a_guide_row_with_no_entry_is_refused(st_engine, tmp_path):
    err = refused(st_engine, tmp_path, TABLE, guide=GUIDE + "\n| **A row added since** | x | y |")

    assert "reading-guide row 'A row added since' has no entry in the split table" in err


def test_a_guide_line_that_is_not_a_table_line_is_refused(st_engine, tmp_path):
    err = refused(st_engine, tmp_path, TABLE, guide=GUIDE + "\n*What to read before each task*")

    assert "reading-guide line '*What to read before each task*' is not a table line" in err


def test_a_guide_row_with_an_empty_title_is_refused(st_engine, tmp_path):
    err = refused(st_engine, tmp_path, TABLE, guide=GUIDE + "\n|  | x | y |")

    assert "reading-guide row '' has no entry in the split table" in err


def test_a_status_line_that_is_no_bullet_is_refused(st_engine, tmp_path):
    err = refused(st_engine, tmp_path, TABLE, status=STATUS + "\nA closing remark, not a bullet.")

    assert "status line 'A closing remark, not a bullet.' is neither a top-level `- **Label**` bullet" in err


def test_an_entry_that_matches_no_row_is_refused(st_engine, tmp_path):
    table = the_table_with(lambda t: t["reading_guide"].append({"match": "A row since deleted", "home": "shared"}))

    assert "split-table entry 'A row since deleted' matches no reading-guide row" in refused(st_engine, tmp_path, table)


def test_a_row_two_entries_match_is_refused(st_engine, tmp_path):
    table = the_table_with(lambda t: t["reading_guide"].append({"match": "Alpha", "home": "shared"}))

    assert ("reading-guide row \"Alpha work — the arc's own row\" is matched by 2 entries: 'Alpha work', 'Alpha'"
            in refused(st_engine, tmp_path, table))


def test_an_entry_that_matches_two_rows_is_refused(st_engine, tmp_path):
    err = refused(st_engine, tmp_path, TABLE, guide=GUIDE + "\n| **Shared lesson one, again** | x | y |")

    assert ("split-table entry 'Shared lesson one' matches 2 reading-guide rows: 'Shared lesson one', "
            "'Shared lesson one, again'") in err


def test_a_status_rule_that_takes_no_bullet_is_refused(st_engine, tmp_path):
    table = the_table_with(lambda t: t["status"].append({"label": "Cross-repo", "to": "shared-status"}))

    assert "status rule 'Cross-repo' matches no status bullet" in refused(st_engine, tmp_path, table)


def test_a_bullet_two_rules_take_is_refused(st_engine, tmp_path):
    table = the_table_with(lambda t: t["status"].append({"label": "Sess", "to": "dropped"}))

    assert "status bullet 'Session 1' is matched by 2 rules: 'Session', 'Sess'" in refused(st_engine, tmp_path, table)


def test_a_table_of_another_version_is_refused(st_engine, tmp_path):
    table = the_table_with(lambda t: t.update(version=2))

    assert "version must be 1, got 2" in refused(st_engine, tmp_path, table)


def test_an_unknown_status_label_is_refused(st_engine, tmp_path):
    err = refused(st_engine, tmp_path, TABLE, status=STATUS + "\n- **Cross-repo:** a sibling repository.")

    assert "status bullet 'Cross-repo:' matches no rule in the split table" in err


def test_a_session_with_no_digest_is_refused(st_engine, tmp_path):
    table = the_table_with(lambda t: t["arcs"][OTHER].update(entries_from_sessions=[4]))

    assert ("arc 'other' names session 4, but the status region has no digest labelled 'Session 4'"
            in refused(st_engine, tmp_path, table))


def test_an_arc_that_names_no_session_gets_its_rows_and_its_next_from_one_opening_handoff(st_engine, tmp_path):
    """No past session becomes an entry at step 5.2 (AB-D43 (3)): each arc's first entry is the handoff that
    brings its rows. An arc with nothing to bring gets no handoff."""
    def no_sessions(table):
        for arc in table["arcs"].values():
            arc["entries_from_sessions"] = []
    source = a_source(tmp_path / "source")
    result = split_dryrun.dry_run(a_table(tmp_path, the_table_with(no_sessions)), source, engine=st_engine)

    assert result.exit_code == 0, result.report
    assert "handoffs, in session order: opening → alpha ZA#1, opening → beta ZB#1\n" in result.report
    assert "3 digest(s) no arc names, not carried: Session 1, Session 2, Session 3" in result.report
    assert last_session(result.on_its_branch(BETA))[2:] == ("### Next", "- the next thing", "- and the one after it", "")


def test_a_session_named_by_two_arcs_is_refused(st_engine, tmp_path):
    table = the_table_with(lambda t: t["arcs"][OTHER].update(entries_from_sessions=[2]))

    assert "session 2 is named by two arcs: 'beta' and 'other'" in refused(st_engine, tmp_path, table)


def test_a_scratch_repository_inside_the_source_is_refused(st_engine, tmp_path):
    source = a_source(tmp_path / "source")
    before = snapshot(source)

    code, out, err = dry_run_cli(st_engine, "--split", a_table(tmp_path), "--source", source,
                                 "--keep", source / "scratch")

    assert code == 2, out + err
    assert f"--keep {source / 'scratch'} is inside the source" in err
    assert snapshot(source) == before


def test_a_scratch_repository_inside_this_repository_is_refused(st_engine, tmp_path):
    inside = Path(split_dryrun.__file__).resolve().parent / "split-dryrun-scratch-never-made"
    assert not inside.exists()

    try:
        code, out, err = dry_run_cli(st_engine, "--split", a_table(tmp_path), "--source", a_source(tmp_path / "source"),
                                     "--keep", inside)
        made = inside.exists()
    finally:  # a drift that lets the run through must not leave a repository inside this one
        shutil.rmtree(inside, ignore_errors=True)

    assert code == 2 and f"--keep {inside} is inside the repository this tool lives in" in err, out + err
    assert not made


def test_a_scratch_folder_that_is_not_empty_is_refused(st_engine, tmp_path):
    (tmp_path / "scratch").mkdir()
    (tmp_path / "scratch" / "left-over.txt").write_text("x")

    code, out, err = dry_run_cli(st_engine, "--split", a_table(tmp_path), "--source", a_source(tmp_path / "source"),
                                 "--keep", tmp_path / "scratch")

    assert code == 2 and "must be absent or an empty folder" in err, out + err


def test_a_refusal_by_the_engine_is_reported_in_its_own_words(st_engine, tmp_path):
    """A row that spells a block marker cannot be handed off — a finding about step 5.2, reported verbatim. Reversed on
    purpose at step 4.2 (contract 1, T-227 (c)): the STAGE refuses it as the author's `payload_error`, naming the role,
    the line and the remedy — before `verify`, whose "block-marker set changed" is now the tool-bug net alone."""
    marked = ALPHA_ROW.replace("`a.md`", "<!-- ref:spelled-in-a-row -->")
    source = a_source(tmp_path / "source", guide=GUIDE.replace(ALPHA_ROW, marked))

    code, out, err = dry_run_cli(st_engine, "--split", a_table(tmp_path), "--source", source, "--keep", tmp_path / "scratch")

    assert code == 2, out + err
    assert "the engine refused the handoff of 'alpha' at stage" in err and "'status': 'payload_error'" in err, err
    assert "in arcs/alpha/context.md: line 15 of the payload" in err, err  # the payload file's line (4.2-5, C9)
    assert "holds the block marker(s) <!-- ref:spelled-in-a-row -->" in err, err
    assert "Name the block in words, then stage again." in err, err


def test_two_read_paths_that_show_different_rows_disagree():
    """The read-path check on its own: the full runs above compare both paths with one set of counts."""
    def run(read_on, rows):
        return split_dryrun.Run(ALPHA, read_on, "", (), rows)

    same = (("arc", "Alpha work"), ("shared", "Shared lesson one"))
    swapped = (("arc", "Alpha work"), ("shared", "Shared lesson two"))

    assert split_dryrun.disagreements_of([run(split_dryrun.ON_ITS_BRANCH, same), run(split_dryrun.ON_MAIN, same)]) == ()
    assert split_dryrun.disagreements_of([run(split_dryrun.ON_ITS_BRANCH, same), run(split_dryrun.ON_MAIN, swapped)]) == (
        "DISAGREE alpha: only on its branch [('shared', 'Shared lesson one')]; "
        "only on main [('shared', 'Shared lesson two')]",)


# ---- the section cutter ------------------------------------------------------------------------------

SUMMARY = """\
arc 'alpha' (ZA): open, bound to branch 'alpha' — this checkout is on it.
── Status ──
- **Environment:** é
── Pre-session reading guide (shared) ──
| Task | Read first |
|---|---|
| **Shared lesson one** | x |

── Recent commits ──
abc1234 a commit
"""


def test_the_cutter_cuts_on_exact_title_lines_and_tolerates_absent_ones():
    titles = ("── Status ──", "── Last session ──", GUIDE_TITLES[0], "── Recent commits ──", "── Uncommitted changes ──")

    sections = cut_sections(SUMMARY, titles)

    assert [(section.title, section.lines) for section in sections] == [
        (split_dryrun.PREAMBLE, ("arc 'alpha' (ZA): open, bound to branch 'alpha' — this checkout is on it.",)),
        ("── Status ──", ("── Status ──", "- **Environment:** é")),
        (GUIDE_TITLES[0], (GUIDE_TITLES[0], "| Task | Read first |", "|---|---|", "| **Shared lesson one** | x |", "")),
        ("── Recent commits ──", ("── Recent commits ──", "abc1234 a commit")),
    ]
    assert sum(section.byte_count for section in sections) == len(SUMMARY.encode("utf-8"))


def test_a_title_spelled_inside_a_line_does_not_start_a_section():
    sections = cut_sections("── Status ──\n  ── Status ── quoted\nmore\n", ("── Status ──",))

    assert [section.lines for section in sections] == [("── Status ──", "  ── Status ── quoted", "more")]
