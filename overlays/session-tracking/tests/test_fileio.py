# test_fileio.py — the one read path and the one write path (session-arcs step 0.5; ARC-D10, ARC-D17).
#
# Every guard has a case where it must fire: the confirm step (a corrupted read-back), the cleanup (a
# failing rename, a missing parent), the permission bits, and UTF-8 under a platform default that is NOT
# UTF-8 — simulated with an ASCII locale, under which the real st-resume died with UnicodeDecodeError.

import ast
import os
import stat
import subprocess
import sys
from pathlib import Path

import pytest

from sessiontracking import fileio

SRC = Path(__file__).parent.parent / "src"
NOT_UTF8 = {"PYTHONCOERCECLOCALE": "0", "LC_ALL": "C", "PYTHONUTF8": "0"}  # default encoding = ASCII


def _temp(path: Path) -> Path:
    return path.with_name(path.name + fileio.TMP_SUFFIX)


# ---- writes ----------------------------------------------------------------------------------

def test_write_creates_the_file_and_leaves_no_temp(tmp_path):
    target = tmp_path / "context.md"
    fileio.write_bytes(target, b"new\n")
    assert target.read_bytes() == b"new\n"
    assert sorted(p.name for p in tmp_path.iterdir()) == ["context.md"]


def test_write_replaces_existing_content(tmp_path):
    target = tmp_path / "context.md"
    target.write_bytes(b"old content, longer than the new one\n")
    fileio.write_bytes(target, b"new\n")
    assert target.read_bytes() == b"new\n"


def test_a_stale_temp_file_from_a_crash_is_replaced(tmp_path):
    target = tmp_path / "context.md"
    _temp(target).write_bytes(b"half-written by a crashed run")
    fileio.write_bytes(target, b"new\n")
    assert target.read_bytes() == b"new\n"
    assert not _temp(target).exists()


def test_the_temp_file_sits_beside_the_target(tmp_path, monkeypatch):
    """Beside it, so os.replace never crosses a filesystem — where it would not be atomic."""
    seen = []
    real_replace = os.replace
    monkeypatch.setattr(fileio.os, "replace", lambda src, dst: (seen.append((Path(src), Path(dst))), real_replace(src, dst)))
    target = tmp_path / "context.md"
    fileio.write_bytes(target, b"x")
    assert seen == [(_temp(target), target)]


def test_write_text_is_utf8_and_never_translates_newlines(tmp_path):
    target = tmp_path / "context.md"
    fileio.write_text(target, "a\r\nb\nc ═ → İ")
    assert target.read_bytes() == "a\r\nb\nc ═ → İ".encode("utf-8")


def test_permission_bits_survive_the_rename(tmp_path):
    target = tmp_path / "context.md"
    target.write_bytes(b"old")
    target.chmod(0o600)
    fileio.write_bytes(target, b"new")
    assert stat.S_IMODE(target.stat().st_mode) == 0o600


# ---- write failures: the target is untouched and the temp file is gone ----------------------------

def test_a_read_back_that_differs_is_refused(tmp_path, monkeypatch):
    target = tmp_path / "context.md"
    target.write_bytes(b"old")
    monkeypatch.setattr(fileio, "_read_back", lambda path: b"ne")  # a short write
    with pytest.raises(fileio.AtomicWriteError):
        fileio.write_bytes(target, b"new")
    assert target.read_bytes() == b"old"
    assert not _temp(target).exists()


def test_a_failing_rename_leaves_the_target_and_removes_the_temp(tmp_path, monkeypatch):
    target = tmp_path / "context.md"
    target.write_bytes(b"old")

    def refuse(src, dst):
        raise PermissionError("the file is open in another program")

    monkeypatch.setattr(fileio.os, "replace", refuse)
    with pytest.raises(PermissionError):
        fileio.write_bytes(target, b"new")
    assert target.read_bytes() == b"old"
    assert not _temp(target).exists()


def test_a_missing_parent_directory_raises_and_creates_nothing(tmp_path):
    with pytest.raises(FileNotFoundError):
        fileio.write_bytes(tmp_path / "absent" / "context.md", b"new")
    assert not (tmp_path / "absent").exists()


# ---- reads -------------------------------------------------------------------------------------

# ---- create_text: a new file, never an overwrite (step 1.6) ------------------------------------

def test_create_writes_a_new_file_as_utf8_without_newline_translation(tmp_path):
    target = tmp_path / "001-entry.md"
    fileio.create_text(target, "sessão\nline two\n")
    assert target.read_bytes() == "sessão\nline two\n".encode("utf-8")
    assert [p.name for p in tmp_path.iterdir()] == ["001-entry.md"]      # no temp file left


def test_create_refuses_a_name_that_is_taken_and_leaves_the_file_as_it_was(tmp_path):
    target = tmp_path / "001-entry.md"
    target.write_text("someone else's entry\n")
    with pytest.raises(FileExistsError):
        fileio.create_text(target, "mine\n")
    assert target.read_text() == "someone else's entry\n"


def test_a_create_that_does_not_read_back_removes_the_file_it_made(tmp_path, monkeypatch):
    target = tmp_path / "001-entry.md"
    monkeypatch.setattr(fileio, "_read_back", lambda path: b"half")
    with pytest.raises(fileio.AtomicWriteError):
        fileio.create_text(target, "the whole entry\n")
    assert not target.exists()


def test_create_in_a_missing_folder_raises_and_creates_nothing(tmp_path):
    with pytest.raises(FileNotFoundError):
        fileio.create_text(tmp_path / "missing" / "001-entry.md", "x")
    assert list(tmp_path.iterdir()) == []


def test_read_normalizes_crlf_and_cr_to_lf(tmp_path):
    target = tmp_path / "context.md"
    target.write_bytes(b"a\r\nb\rc\n")
    assert fileio.read_text(target) == "a\nb\nc\n"


def test_utf8_survives_a_platform_default_that_is_not_utf8(tmp_path):
    """Round trip in a subprocess whose default encoding is ASCII: plain open() would fail both ways.

    The script source stays ASCII (`\\u2713`, not the character): under an ASCII locale Python decodes
    the command line with surrogate escapes and cannot compile a non-ASCII `-c` script — this test's
    first version failed for exactly that reason, against a correct implementation."""
    target = tmp_path / "context.md"
    target.write_bytes("═ → — İ\n".encode("utf-8"))
    script = (
        "import sys; from pathlib import Path; from sessiontracking import fileio\n"
        "p = Path(sys.argv[1]); text = fileio.read_text(p); fileio.write_text(p, text + '\\u2713\\n')\n"
    )
    env = {**os.environ, **NOT_UTF8, "PYTHONPATH": str(SRC)}
    proc = subprocess.run([sys.executable, "-c", script, str(target)], capture_output=True, env=env)
    assert proc.returncode == 0, proc.stderr.decode("utf-8", "replace")
    assert target.read_bytes() == "═ → — İ\n✓\n".encode("utf-8")


# ---- one read path, one write path: no module bypasses this one -----------------------------------

_FILE_IO_METHODS = {"read_text", "write_text", "write_bytes"}  # read_bytes is encoding-free: allowed


def _bypasses(source: str) -> list:
    """Calls that read or write a file without going through fileio — parsed, so a docstring or a
    comment that mentions write_text never counts."""
    found = []
    for node in ast.walk(ast.parse(source)):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        if isinstance(func, ast.Name) and func.id == "open":
            found.append((node.lineno, "open()"))
        elif (isinstance(func, ast.Attribute) and func.attr in _FILE_IO_METHODS
              and not (isinstance(func.value, ast.Name) and func.value.id == "fileio")):
            found.append((node.lineno, f".{func.attr}()"))
    return found


def test_no_module_reads_or_writes_a_file_except_through_fileio():
    """ARC-D10's "one write path" (and ARC-D17's UTF-8) hold only if nothing goes around them; an
    atomic write and a direct one produce the same bytes, so no output-based test can tell."""
    offenders = {
        str(path.relative_to(SRC)): hits
        for path in sorted(SRC.rglob("*.py")) if path.name != "fileio.py"
        for hits in [_bypasses(path.read_text(encoding="utf-8"))] if hits
    }
    assert offenders == {}


def test_the_bypass_scan_can_fire():
    """Negative control for the scan itself — and proof a docstring mention is ignored."""
    source = 'def f(p):\n    """Uses write_text() in prose."""\n    p.write_text("x")\n    open(p)\n'
    assert _bypasses(source) == [(3, ".write_text()"), (4, "open()")]
    assert _bypasses("fileio.write_text(p, 'x')\np.read_bytes()\n") == []


def _decodes_in_the_platform_encoding(source: str) -> list:
    """subprocess-style calls that decode output (`text=True` / `universal_newlines=True`) without
    naming an `encoding=` — the third I/O channel, after file reads and writes."""
    found = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Call):
            keywords = {k.arg: k.value for k in node.keywords}
            decodes = any(isinstance(keywords.get(k), ast.Constant) and keywords[k].value is True
                          for k in ("text", "universal_newlines"))
            if decodes and "encoding" not in keywords:
                found.append(node.lineno)
    return found


def test_no_subprocess_output_is_decoded_in_the_platform_encoding():
    """FOUND BY THE REAL st-resume, after the file reads were fixed: its git_log / run: / ref_key:
    steps decoded command output with text=True, and died under a non-UTF-8 default."""
    offenders = {
        str(path.relative_to(SRC)): lines
        for path in sorted(SRC.rglob("*.py"))
        for lines in [_decodes_in_the_platform_encoding(path.read_text(encoding="utf-8"))] if lines
    }
    assert offenders == {}


def test_the_decoding_scan_can_fire():
    assert _decodes_in_the_platform_encoding("run(c, text=True)\nrun(c, universal_newlines=True)\n") == [1, 2]
    assert _decodes_in_the_platform_encoding("run(c, text=True, encoding='utf-8')\nrun(c)\n") == []
