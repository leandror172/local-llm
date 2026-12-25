"""``st-arc``'s library (session-arcs step 1.8; ARC-D11, ARC-D13, AB-D22): the checks a new arc's key
and name must pass (``keys``), and the folder a new arc starts with (``scaffold``).

Top-level beside ``arc`` and ``entry``, not inside ``handoff``: ``st-arc list`` and resume's arc views
(Phase 2) read arcs with the same reader, and ``handoff`` and ``resume`` never import each other.
``keys`` and ``scaffold`` write nothing: git is read through an injected adapter
(``handoff.gitio.SubprocessGit`` in production), and the scaffold is returned as text. The command
itself (slices B, C) is ``cli`` (``st-arc``) over ``lifecycle`` — ``start`` / ``adopt`` / ``bind`` /
``close``, each ONE commit or nothing — and ``listing``; its branch, worktree and commit steps are
``gitops.ArcGit``. ``closing`` is close's move in memory: texts in, texts out, and the proof that the
move conserves the task files.
"""
