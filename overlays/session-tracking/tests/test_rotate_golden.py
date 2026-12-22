# test_rotate_golden.py
#
# Golden-output characterization of rotate-session-log.sh — session-arcs build step 0.1.
#
# Every test asserts the WHOLE observable result with exact equality: exit code, stdout,
# stderr, and the byte content of every file and directory under `.claude/` afterwards
# (`tools/` excluded — it only holds the script under test; `handoff/` too — since step 4.2 it holds the register
# that makes the fixture a tracked project, which `st-rotate` asks first). `test_rotate.py` keeps the older
# substring contract tests; these goldens are what a port must reproduce.
#
# Implementation seam: `rotate` is parametrized over IMPLEMENTATIONS — the in-process Python port
# (`sessiontracking.handoff.rotation`, step 0.2) and, since step 0.7, the shipped script, now a thin
# POSIX wrapper that execs `st-rotate` (the `st_engine` launchers, first on PATH). Every golden runs
# against both: the wrapper variant pins the passthrough over REAL process stdio — exit codes, the
# CR that leaks into stdout, UTF-8 arrows — and the root derived from the script's own location
# (it runs from the fixture's parent directory, never the fixture root). Until 0.7 that variant ran the bash itself;
# the AB-D8 flip held it as a strict xfail, retired with the bash.
#
# Goldens marked KNOWN DEFECT pin today's behaviour where it contradicts the script's own
# header or intent. Whether a port keeps or fixes each one is an open build decision; until
# it is made, they hold the port to today's output like every other golden.
#
# Fixtures are bytes literals on purpose: a CRLF or no-final-newline fixture stored as a file
# would be at the mercy of git's line-ending conversion on checkout.

import functools
import io
import os
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Optional

import pytest

SCRIPT = Path(__file__).parent.parent / "files" / "rotate-session-log.sh"
DIR = None  # value of a directory entry in a tree snapshot

Tree = Dict[str, Optional[bytes]]


@dataclass(frozen=True)
class Outcome:
    returncode: int
    stdout: str
    stderr: str
    tree: Tree


def _snapshot(claude_dir: Path) -> Tree:
    """Every path under .claude/ except tools/ and handoff/ (the register that makes the project tracked, step 4.2):
    files map to bytes, directories to DIR."""
    tree: Tree = {}
    for path in sorted(claude_dir.rglob("*")):
        rel = path.relative_to(claude_dir).as_posix()
        if rel.split("/")[0] in ("tools", "handoff"):
            continue
        tree[rel + "/" if path.is_dir() else rel] = DIR if path.is_dir() else path.read_bytes()
    return tree


def _run_wrapper(root: Path, *args: str, engine: Path) -> Outcome:
    script = root / ".claude" / "tools" / SCRIPT.name
    script.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy(SCRIPT, script)
    script.chmod(0o755)
    env = dict(os.environ, LC_ALL="C.UTF-8", PATH=f"{engine}{os.pathsep}{os.environ['PATH']}")
    # Bytes, decoded explicitly: text=True would turn the CR in a CRLF heading into a newline.
    # cwd = the fixture's parent: NOT the root (so the root must come from the script's location),
    # and NOT pytest's cwd (a wrapper that wrongly rotated $PWD would rotate a REAL repository).
    proc = subprocess.run([str(script), *args], capture_output=True, env=env, cwd=root.parent)
    return Outcome(
        proc.returncode,
        proc.stdout.decode("utf-8"),
        proc.stderr.decode("utf-8"),
        _snapshot(root / ".claude"),
    )


def _run_python(root: Path, *args: str) -> Outcome:
    # Imported here so the wrapper variant still collects if the port fails to import.
    from sessiontracking.handoff import rotation

    out, err = io.StringIO(), io.StringIO()  # newline="\n" by default: no CR translation
    from sessiontracking.roots import Roots

    returncode = rotation.main(list(args), Roots.in_repo_default(root), out=out, err=err)
    return Outcome(returncode, out.getvalue(), err.getvalue(), _snapshot(root / ".claude"))


IMPLEMENTATIONS = {"python": _run_python, "wrapper": _run_wrapper}


@pytest.fixture(params=sorted(IMPLEMENTATIONS))
def rotate(request, st_engine):
    if request.param == "wrapper":
        return functools.partial(_run_wrapper, engine=st_engine)
    return IMPLEMENTATIONS[request.param]


def _layout(root: Path, log: bytes, archive: Optional[Tree] = None) -> None:
    """Write .claude/session-log.md and the register; create archive/ (with files) only when given."""
    claude = root / ".claude"
    claude.mkdir()
    (claude / "session-log.md").write_bytes(log)
    # a TRACKED project (step 4.2, AB-D37 (5), ruled 2026-12-17): st-rotate refuses one that holds no register
    (claude / "handoff").mkdir()
    shutil.copy(SCRIPT.parent / "registry.yaml", claude / "handoff" / "registry.yaml")
    if archive is not None:
        (claude / "archive").mkdir()
        for name, content in archive.items():
            (claude / "archive" / name).write_bytes(content)


def archiving(heading: str, name: str) -> str:
    return f"Archiving: {heading} → {name}\n"


def done(archived: int, kept: int = 1) -> str:
    return f"Done. Archived {archived} entries. session-log.md now has {kept} entries.\n"


HEADER = (
    b"# Session Log\n"
    b"\n"
    b"**Current Session:** 2026-06-15 - Session 91: P1 Rotate Rewrite\n"
    b"\n"
    b"---\n"
    b"\n"
)
H91 = "## 2026-06-15 - Session 91: P1 Rotate Rewrite"
H89 = "## 2026-06-12 - Session 89: Handoff pipeline fixes P1-P5"
H88 = "## 2026-06-11 - Session 88: Stage promote implementation"
# An entry spans its heading up to the line before the next heading — separator included.
E91 = H91.encode() + b"\n\nNewest body.\n\n---\n\n"
E89 = H89.encode() + b"\n\nMiddle body.\n\n---\n\n"
E88 = H88.encode() + b"\n\nOldest body.\n\n---\n"
N89 = "session-log-2026-06-12-s89-handoff-pipeline-fixes-p1-p5.md"
N88 = "session-log-2026-06-11-s88-stage-promote-implementation.md"


def _spill_one(heading: str) -> bytes:
    """A log whose single spilled entry (the oldest) carries `heading`."""
    return HEADER + E91 + heading.encode() + b"\nbody\n"


# ---- the normal path ----------------------------------------------------------

def test_one_entry_is_a_noop_that_still_creates_archive_dir(tmp_path, rotate):
    _layout(tmp_path, HEADER + E91)

    assert rotate(tmp_path) == Outcome(
        0,
        "session-log.md has 1 session entries (threshold: 1) — no rotation needed.\n",
        "",
        {"archive/": DIR, "session-log.md": HEADER + E91},
    )


def test_three_entries_spill_two_archives(tmp_path, rotate):
    _layout(tmp_path, HEADER + E91 + E89 + E88, archive={})

    assert rotate(tmp_path) == Outcome(
        0,
        archiving(H89, N89) + archiving(H88, N88) + done(2),
        "",
        {
            "archive/": DIR,
            f"archive/{N88}": E88,
            f"archive/{N89}": E89,
            "session-log.md": HEADER + E91,
        },
    )


def test_keep_2_spills_only_the_oldest(tmp_path, rotate):
    _layout(tmp_path, HEADER + E91 + E89 + E88, archive={})

    assert rotate(tmp_path, "--keep", "2") == Outcome(
        0,
        archiving(H88, N88) + done(1, kept=2),
        "",
        {"archive/": DIR, f"archive/{N88}": E88, "session-log.md": HEADER + E91 + E89},
    )


def test_keep_0_archives_every_entry_and_leaves_only_the_header(tmp_path, rotate):
    _layout(tmp_path, HEADER + E91 + E89, archive={})

    assert rotate(tmp_path, "--keep", "0") == Outcome(
        0,
        archiving(H91, "session-log-2026-06-15-s91-p1-rotate-rewrite.md")
        + archiving(H89, N89)
        + done(2, kept=0),
        "",
        {
            "archive/": DIR,
            "archive/session-log-2026-06-15-s91-p1-rotate-rewrite.md": E91,
            f"archive/{N89}": E89,
            "session-log.md": HEADER,
        },
    )


def test_existing_archive_with_the_same_name_is_overwritten(tmp_path, rotate):
    _layout(tmp_path, HEADER + E91 + E89, archive={N89: b"an earlier rotation\n"})

    assert rotate(tmp_path) == Outcome(
        0,
        archiving(H89, N89) + done(1),
        "",
        {"archive/": DIR, f"archive/{N89}": E89, "session-log.md": HEADER + E91},
    )


def test_unknown_argument_fails_before_touching_anything(tmp_path, rotate):
    _layout(tmp_path, HEADER + E91 + E89)

    assert rotate(tmp_path, "--bogus") == Outcome(
        1, "Unknown argument: --bogus\n", "", {"session-log.md": HEADER + E91 + E89}
    )


# ---- archive filenames ----------------------------------------------------------

@pytest.mark.parametrize("heading, name", [pytest.param(*case[:2], id=case[2]) for case in [
    # The real s138–s140 headings, and the filenames already on disk in llm's .claude/archive/.
    ("## 2026-08-18 - Session 138: T-136 CLOSED — one test command for the whole repo: "
     "894 tests across six suites, not 416; T-138 filed; PR #90 open",
     "session-log-2026-08-18-s138-t-136-closed-one-test-command-for-the-wh.md", "real-s138"),
    ("## 2026-08-19 - Session 139: T-137 closed on a FALSE premise; P3-T0 criterion 5 "
     "MEASURED in both halves — (B) needs three operations, not one; PRs #91 + #92 open",
     "session-log-2026-08-19-s139-t-137-closed-on-a-false-premise-p3-t0-cr.md", "real-s139"),
    ("## 2026-08-20 - Session 140: P3-D1 FROZEN on (B) — four operations, the magnitude "
     "corrected AT the freeze, and remedy 2 built + measured live",
     "session-log-2026-08-20-s140-p3-d1-frozen-on-b-four-operations-the-ma.md", "real-s140"),
    # An em-dash separator, which mechanics' heading regex also accepts.
    ("## 2026-06-12 — Session 89: Em dash separator",
     "session-log-2026-06-12-s89-em-dash-separator.md", "em-dash-separator"),
    # Truncation happens AFTER edge-stripping, so a separator at position 40 survives.
    ("## 2026-06-12 - Session 89: abcdefghij abcdefghij abcdefghij abcdef xyz",
     "session-log-2026-06-12-s89-abcdefghij-abcdefghij-abcdefghij-abcdef-.md", "hyphen-at-40"),
    # `tr` lowercases ASCII only: İ and ß become separators, not letters. (Python's
    # str.lower() would turn İ into "i" plus a combining dot and keep an extra "i".)
    ("## 2026-06-12 - Session 89: İzmir Straße",
     "session-log-2026-06-12-s89-zmir-stra-e.md", "ascii-only-lowercase"),
    # The session number is copied as TEXT: leading zeros survive.
    ("## 2026-06-12 - Session 007: Padded number",
     "session-log-2026-06-12-s007-padded-number.md", "number-kept-as-text"),
    # No "Session N: " — the title is discarded and N falls back to 0.
    ("## 2026-06-12 weird heading with no session number",
     "session-log-2026-06-12-s0.md", "no-session-marker"),
    # Starts with "## 20" but carries no date.
    ("## 2020 retrospective",
     "session-log-unknown-date-s0.md", "no-date"),
]])
def test_archive_filename(tmp_path, rotate, heading, name):
    _layout(tmp_path, _spill_one(heading), archive={})

    assert rotate(tmp_path) == Outcome(
        0,
        archiving(heading, name) + done(1),
        "",
        {
            "archive/": DIR,
            f"archive/{name}": heading.encode() + b"\nbody\n",
            "session-log.md": HEADER + E91,
        },
    )


# ---- line endings -----------------------------------------------------------------

def test_crlf_bytes_are_preserved_and_the_cr_leaks_into_stdout(tmp_path, rotate):
    kept = b"## 2026-01-02 - Session 2: New\r\nbody2\r\n\r\n"
    spilled = b"## 2026-01-01 - Session 1: Old Title\r\nbody1\r\n"
    _layout(tmp_path, b"# Log\r\n\r\n" + kept + spilled, archive={})

    assert rotate(tmp_path) == Outcome(
        0,
        archiving("## 2026-01-01 - Session 1: Old Title\r",
                  "session-log-2026-01-01-s1-old-title.md") + done(1),
        "",
        {
            "archive/": DIR,
            "archive/session-log-2026-01-01-s1-old-title.md": spilled,
            "session-log.md": b"# Log\r\n\r\n" + kept,
        },
    )


def test_a_lone_cr_is_not_a_line_break(tmp_path, rotate):
    """Only LF ends a line (grep/sed semantics). `bytes.splitlines` would also split at a lone CR,
    cutting the heading to "...Old" and renaming the archive."""
    spilled = b"## 2026-01-01 - Session 1: Old\rTitle\nbody\rmore\n"
    _layout(tmp_path, HEADER + E91 + spilled, archive={})

    assert rotate(tmp_path) == Outcome(
        0,
        archiving("## 2026-01-01 - Session 1: Old\rTitle", "session-log-2026-01-01-s1-old-title.md")
        + done(1),
        "",
        {
            "archive/": DIR,
            "archive/session-log-2026-01-01-s1-old-title.md": spilled,
            "session-log.md": HEADER + E91,
        },
    )


# ---- known defects ------------------------------------------------------------------

def test_known_defect_dry_run_creates_the_archive_dir(tmp_path, rotate):
    """KNOWN DEFECT — `mkdir -p` runs before the dry-run check, so --dry-run is not
    write-free. (`test_rotate.py`'s dry-run test cannot see this: its fixture pre-creates
    archive/.)"""
    _layout(tmp_path, HEADER + E91 + E89)

    assert rotate(tmp_path, "--dry-run") == Outcome(
        0,
        f"[dry-run] Would archive: {H89} → {N89}\n[dry-run] No changes made.\n",
        "",
        {"archive/": DIR, "session-log.md": HEADER + E91 + E89},
    )


def test_unterminated_final_line_is_archived_not_lost(tmp_path, rotate):
    """AB-D8 FLIP. The bash ends the last entry at `wc -l`, which counts newlines, so a final line
    with no newline is left out of the archive and the truncation then removes it from the log —
    it exists nowhere afterwards. The port archives it, byte-exact (no newline is added)."""
    spilled = b"## 2026-01-01 - Session 1: Old\nbody1\nno-eol"
    _layout(tmp_path, HEADER + E91 + spilled, archive={})

    assert rotate(tmp_path) == Outcome(
        0,
        archiving("## 2026-01-01 - Session 1: Old", "session-log-2026-01-01-s1-old.md") + done(1),
        "",
        {
            "archive/": DIR,
            "archive/session-log-2026-01-01-s1-old.md": spilled,
            "session-log.md": HEADER + E91,
        },
    )


def test_known_defect_title_after_last_session_marker_number_from_first(tmp_path, rotate):
    """KNOWN DEFECT — the title comes from a greedy `sed` (text after the LAST "Session N: "),
    the number from `head -1` (the FIRST), so they can describe different markers."""
    heading = "## 2026-01-01 - Session 1: Fix Session 3: thing"
    _layout(tmp_path, _spill_one(heading), archive={})

    assert rotate(tmp_path) == Outcome(
        0,
        archiving(heading, "session-log-2026-01-01-s1-thing.md") + done(1),
        "",
        {
            "archive/": DIR,
            "archive/session-log-2026-01-01-s1-thing.md": heading.encode() + b"\nbody\n",
            "session-log.md": HEADER + E91,
        },
    )


def test_known_defect_heading_inside_a_code_fence_splits_the_newest_entry(tmp_path, rotate):
    """KNOWN DEFECT — entries are found by `grep "^## 20"`, which knows nothing of markdown. A
    fenced line starting "## 20" inside the NEWEST entry counts as an entry, so with keep=1
    the newest entry is cut mid-fence and its tail is archived as a nameless entry."""
    newest_head = H91.encode() + b"\n\n```\n"
    fenced_tail = b"## 2026-01-01 example inside a fence\n```\n\n---\n\n"
    _layout(tmp_path, HEADER + newest_head + fenced_tail + E89, archive={})

    assert rotate(tmp_path) == Outcome(
        0,
        archiving("## 2026-01-01 example inside a fence", "session-log-2026-01-01-s0.md")
        + archiving(H89, N89)
        + done(2),
        "",
        {
            "archive/": DIR,
            "archive/session-log-2026-01-01-s0.md": fenced_tail,
            f"archive/{N89}": E89,
            "session-log.md": HEADER + newest_head,
        },
    )
