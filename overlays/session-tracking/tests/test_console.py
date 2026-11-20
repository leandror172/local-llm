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

    proc = _run("sessiontracking.handoff.harvest", "--repo-root", str(repo))

    assert proc.returncode == 0, proc.stderr.decode("utf-8", "replace")
    assert proc.stdout.decode("utf-8") == "feat: a → b\ninit\n"
