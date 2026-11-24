# test_fileio.py — the one read path and the one write path (session-arcs step 0.5; ARC-D10, ARC-D17).
#
# Every guard has a case where it must fire: the confirm step (a corrupted read-back), the cleanup (a
# failing rename, a missing parent), the permission bits, and UTF-8 under a platform default that is NOT
# UTF-8 — simulated with an ASCII locale, under which the real st-resume died with UnicodeDecodeError.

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

def test_read_normalizes_crlf_and_cr_to_lf(tmp_path):
    target = tmp_path / "context.md"
    target.write_bytes(b"a\r\nb\rc\n")
    assert fileio.read_text(target) == "a\nb\nc\n"


def test_utf8_survives_a_platform_default_that_is_not_utf8(tmp_path):
    """Round trip in a subprocess whose default encoding is ASCII: plain open() would fail both ways."""
    target = tmp_path / "context.md"
    target.write_bytes("═ → — İ\n".encode("utf-8"))
    script = (
        "import sys; from pathlib import Path; from sessiontracking import fileio\n"
        "p = Path(sys.argv[1]); text = fileio.read_text(p); fileio.write_text(p, text + '✓\\n')\n"
    )
    env = {**os.environ, **NOT_UTF8, "PYTHONPATH": str(SRC)}
    proc = subprocess.run([sys.executable, "-c", script, str(target)], capture_output=True, env=env)
    assert proc.returncode == 0, proc.stderr.decode("utf-8", "replace")
    assert target.read_bytes() == "═ → — İ\n✓\n".encode("utf-8")
