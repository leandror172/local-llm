"""The mark of a ``!`` line the ENGINE made (session-arcs step 4.2; 4.2-10, mend 2; AB-D37 (2)).

``st-resume --out`` repeats every warning of the engine's, and never an author's line that starts with ``!`` (an image in
a status text). Neither the section a line stands in nor its first character tells the two apart — the engine warns at the
summary's top, in the arc's header and inside its generated views — so a warning is marked WHERE IT IS MADE. An
``EngineWarning`` is a ``str`` for whatever prints, filters or compares it.
"""

from __future__ import annotations


class EngineWarning(str):
    """A line the engine made to warn, its ``! `` included."""
