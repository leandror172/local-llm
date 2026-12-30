---
handle: ARCS#3
title: Pull request 98 merged; T-245 is next, on a branch of its own
written: 2026-12-29T22:15:58-03:00
summary: |-
  The slips slice is on `master` (pull request 98, `d13e5ed`, its tree the tested one), and this arc moved to `feat/installer-calls-install`, cut from it. Nothing of T-245 is begun: the next session starts it with a read-only measurement of what the overlay installer does today, and brings the user the choices before building.
---

### Context

The end of the conversation that made `ARCS#1` and `ARCS#2`. The user's words: "yes, merge it"; then, asked whether to start T-245 with its measurement, "We'll continue next session, handoff".

### What Was Done

- Pull request 98 merged, bound to the tested commit `337ea8c`; local `master` moved to `d13e5ed`.
- `st-arc bind` moved this arc to `feat/installer-calls-install`. No code changed.

### Decisions Made

- **A handoff after a merge goes on the next branch,** not on the merged one, where its entry would not reach `master` without another pull request.

### Gotchas

- **`feat/p3-d10-freeze` was cut before the slips slice:** checked out in this repository, it puts the previous engine under every `st-*` command on this machine. Merge `master` into it first.
- **`st-arc list` says "refs disagree" of this arc:** older branches still name the branch it was bound to before; the row itself is right.
