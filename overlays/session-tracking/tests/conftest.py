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
