"""Suite-wide isolation (session-arcs step 0.4).

The tracking root is resolved from $SESSION_TRACKING_ROOT before git config, so a value exported in
the developer's shell would silently move every test's tracking files. Clear it for every test; a
test that wants it sets it with monkeypatch.
"""

import pytest

from sessiontracking.roots import ENV_VAR


@pytest.fixture(autouse=True)
def _no_tracking_root_from_the_shell(monkeypatch):
    monkeypatch.delenv(ENV_VAR, raising=False)


# ---- the engine the .sh wrappers find on PATH (session-arcs step 0.7) ---------------------------
# Since 0.7 the two scripts under files/ are thin wrappers that exec `st-rotate` / `st-harvest`;
# since 1.8 `st-arc` is tested only through its launcher, beside `st-handoff` / `st-resume`.
# Tests must not depend on the developer's real `uv tool` install (it follows whatever branch llm
# has checked out), so a session fixture writes launchers that run THIS tree's src/ — in the
# mutation tool's scratch copy, that is the mutated code — and tests put it FIRST on PATH (`f"{st_engine}{os.pathsep}{PATH}"`).

import shlex
import sys
from pathlib import Path

_SRC = Path(__file__).resolve().parent.parent / "src"
ENGINE_COMMANDS = {
    "st-rotate": "sessiontracking.handoff.rotation",
    "st-harvest": "sessiontracking.handoff.harvest",
    # step 1.8: `st-arc`, and the two commands its end-to-end tests drive right after it
    "st-arc": "sessiontracking.arcs.cli",
    "st-handoff": "sessiontracking.handoff.cli",
    "st-resume": "sessiontracking.resume.cli",
    # step 3.1: `st-tracking init --external`
    "st-tracking": "sessiontracking.store.cli",
}


@pytest.fixture(scope="session")
def st_engine(tmp_path_factory) -> Path:
    """A directory holding a launcher per `ENGINE_COMMANDS` entry over this tree's src/."""
    bin_dir = tmp_path_factory.mktemp("st-engine")
    for command, module in ENGINE_COMMANDS.items():
        launcher = bin_dir / command
        launcher.write_text(
            "#!/bin/sh\n"
            f"exec env PYTHONPATH={shlex.quote(str(_SRC))} {shlex.quote(sys.executable)} -m {module} \"$@\"\n"
        )
        launcher.chmod(0o755)
    return bin_dir

