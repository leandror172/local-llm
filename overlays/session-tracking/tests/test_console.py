# test_console.py — the st-* commands write UTF-8 (ARC-D17: native Windows).
#
# On native Windows a PIPED stdout uses the ANSI code page (cp1252), which has no "═" or "→".
# Simulated here with PYTHONIOENCODING=cp1252 on a piped subprocess: before the fix, st-resume died
# with UnicodeEncodeError on its first banner line. Native Windows is checked in build Phase 5.

import os
import subprocess
import sys
from pathlib import Path

OVERLAY = Path(__file__).parent.parent
REGISTRY = OVERLAY / "files" / "registry.yaml"
WIDE = "═══ step → done"


def _env() -> dict:
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(PYTHONIOENCODING="cp1252", PYTHONPATH=str(OVERLAY / "src"),
               GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")
    return env


def _repo(path: Path, *subjects: str) -> Path:
    path.mkdir()
    run = lambda *a: subprocess.run(["git", *a], cwd=path, check=True, capture_output=True, env=_env())
    run("init", "-q", "-b", "master")
    for subject in ("init", *subjects):
        run("-c", "user.name=t", "-c", "user.email=t@e", "commit", "-q", "--allow-empty", "-m", subject)
    return path


def _run(module: str, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, "-m", module, *args], capture_output=True, env=_env())


def test_st_resume_prints_characters_the_ansi_code_page_lacks(tmp_path):
    repo = _repo(tmp_path / "repo")
    config = tmp_path / "resume.yaml"
    config.write_text(f"version: 1\nsteps:\n  - kind: text\n    lines: ['{WIDE}']\n", encoding="utf-8")

    proc = _run("sessiontracking.resume.cli", "--repo-root", str(repo), "--registry", str(REGISTRY),
                "--config", str(config))

    assert proc.returncode == 0, proc.stderr.decode("utf-8", "replace")
    assert proc.stdout.decode("utf-8") == WIDE + "\n"


def test_st_harvest_prints_a_subject_the_ansi_code_page_lacks(tmp_path):
    repo = _repo(tmp_path / "repo", "feat: a → b")
    # a TRACKED project (step 4.2, AB-D37 (5)): st-harvest refuses one that holds no register; untracked by git
    (repo / ".claude" / "handoff").mkdir(parents=True)
    (repo / ".claude" / "handoff" / "registry.yaml").write_bytes(REGISTRY.read_bytes())

    proc = _run("sessiontracking.handoff.harvest", "--repo-root", str(repo))

    assert proc.returncode == 0, proc.stderr.decode("utf-8", "replace")
    assert proc.stdout.decode("utf-8") == "feat: a → b\ninit\n"


def test_st_resume_reads_utf8_tracking_files_under_a_non_utf8_default(tmp_path):
    """Step 0.5: the READ side. With an ASCII default encoding (simulated: C locale, no UTF-8 mode)
    the real st-resume died with UnicodeDecodeError — first reading a tracking file, then, once that
    was fixed, decoding a git_log step's output. This test covers both channels."""
    repo = _repo(tmp_path / "repo", "feat: x → y")
    (repo / ".claude").mkdir()
    (repo / ".claude" / "session-log.md").write_bytes(
        "# Session Log\n\n## 2026-01-01 - Session 1: T\n\n### Next\n\n- ═ next → step\n".encode("utf-8"))
    config = tmp_path / "resume.yaml"
    config.write_text("version: 1\nsteps:\n  - kind: log_next\n  - kind: git_log\n", encoding="utf-8")
    env = {**_env(), "PYTHONCOERCECLOCALE": "0", "LC_ALL": "C", "PYTHONUTF8": "0"}
    env.pop("PYTHONIOENCODING")

    proc = subprocess.run([sys.executable, "-m", "sessiontracking.resume.cli", "--repo-root", str(repo),
                           "--registry", str(REGISTRY), "--config", str(config)], capture_output=True, env=env)

    assert proc.returncode == 0, proc.stderr.decode("utf-8", "replace")
    out = proc.stdout.decode("utf-8")
    assert "- ═ next → step" in out      # a tracking FILE read
    assert "feat: x → y" in out          # COMMAND output (git_log runs through run_shell)
