# Session Log

**Current Layer:** Layer 5+ — session-tracking v12 (session arcs): Phase 1 in progress on feat/session-arcs (1.1–1.5 built, unpushed), 1.6 next on the user's go-ahead (AB-D19 decided); oficina P3 parked on feat/p3-d10-freeze until adopted as the first arc
**Current Session:** 2026-12-06 — Session 145: Session-arcs v12 Phase 1 — 1.3 arc markers, 1.4 fetch with hash, 1.5 stale-base + branch guards; AB-D16–AB-D19

---
## 2026-12-06 - Session 145: Session-arcs v12 Phase 1 — 1.3 arc markers, 1.4 fetch with hash, 1.5 stale-base + branch guards; AB-D16–AB-D19

### Context

Resumed at step 1.3 of the session-arcs v12 build. The user confirmed each step and decided every open choice (AB-D16 to AB-D19).

### What Was Done

- Step 1.3 — arc markers found by scope, counted by the verifier (commit 6e91c0a)
- Step 1.4 — the region fetch with a base hash, first consumer that runs register schema 2 (commit 4bb7f7d)
- Step 1.5 — stale-base check, branch guards, run-directory collision refused (commit 659a4dc)
- AB-D19 decided — step 1.6's seven open choices and its build traps recorded (commit 62e7dab)
- Repo suite 1494 to 1612; mutation table 82 to 117 rows; the installer's verify output unchanged in all five repos after every step
- This handoff is the first live use of a base on a payload role header

### Decisions Made

- AB-D16: a block's marker prefix follows the role's scope — no register field
- AB-D17: the six wire choices of the fetch (base on line 1, 16 hex, folder name for the arc, only ref_block and field fetchable, an absent block is an error, a shared role accepts an arc)
- AB-D18: the base rides on the role header; schema 2 demands it; branch guards built at 1.5 and wired at 1.6; a detached HEAD refused for every schema-2 handoff
- AB-D19: seven choices for 1.6 — see the build plan
- The same-second stage is refused now; run names become unique by construction at 1.6
- Step 1.6 is built in a fresh session, from the recorded decisions

### Next

- Session-arcs step 1.6 — session entries, and the handoff learning schema 2 and arcs; read AB-D19 first
- Build schema 2 as a path beside v1, dispatched on the register's version — the working tree is the live engine for five repos
- P3 stays parked on feat/p3-d10-freeze

### Gotchas

- A test that deletes a marker from the modified text never reaches the marker check — the byte comparison fires first; the marker must travel inside the edit
- Comparing two command outputs proves nothing unless one of them is asserted to have succeeded — two failures compare equal
- An assertion on the words "not found" is satisfied by any other file's not-found message; assert the path or the marker
- The tool interpreter behind the installed commands has no pytest; system python3 with PYTHONPATH does
- A diff run through the command rewriter printed "Files are identical" for files that differed — use `command diff` and its exit code
- A comparison against the previous commit's code must print which copy it imported, or it may compare the tree with itself
- Two failed stages in one second nest one run directory inside the other — measured, not fixed; owned by 1.6's run naming
- `overlays/install-overlay.py` is stored 100644 while the README runs it directly; T-138 counted only shell files
