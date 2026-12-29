"""The external tracking store (session-arcs Phase 3; ARC-D9, ARC-D16, AB-D25).

``layout`` says where things are and what a folder is — pure, so the later slices (3.2's "git data
missing" message, 3.4's two git adapters) import it without running anything. ``init`` is
``st-tracking init --external``: it creates or adopts a store and sets the clone's pointer. ``cli`` is
the command.
"""
