# Session Log

**Current Layer:** Layer 5+ — session-tracking v12 (session arcs): Phase 1 built; Phase 2 steps 2.1 and 2.2 built and pushed on feat/session-arcs; 2.3 (resume.yaml v2) and 2.4 (the watch list) wait for the user's go-ahead; oficina P3 parked on feat/p3-d10-freeze until adopted as the first arc
**Current Session:** 2026-12-08 — Session 148: Session-arcs v12 — T-154 (a)(b)(c) closed, AB-D24; Phase 2 steps 2.1 (st-resume ARC) and 2.2 (the open-arc list, recent sessions) BUILT

---
## 2026-12-08 - Session 148: Session-arcs v12 — T-154 (a)(b)(c) closed, AB-D24; Phase 2 steps 2.1 (st-resume ARC) and 2.2 (the open-arc list, recent sessions) BUILT

### Context

Resumed on `feat/session-arcs` with Phase 1 built and Phase 2 waiting on the user's go-ahead. The user chose T-154 (a) and (c) first, then step 2.1, deferred the one-command close to step 4.2, and later moved T-154 (b) up after saying they sometimes land a branch by rebase.

### What Was Done

- T-154 (a), (c): `st-arc close` and `bind` make the handoff's moved-on check; the rule moved to `arcs/elsewhere.py` and reads the arc's one file on every ref in two git processes (1.4 s to 0.27 s on 34 refs)
- T-154 (b), AB-D24: a ref left behind by a rebase or a squash-merge is not news; an undo (bind away and back) still refuses; the three refusals name the leftover remedy as the user's decision to confirm
- Step 2.1 slice A: `st-resume ARC` — resume.yaml's v1 step list made arc-aware under register schema 2; four tests that pinned the summary's refusal of schema 2 inverted, not deleted
- Step 2.1 slice B: an arc not in the working tree is read from the ref that names itself as its branch (`resume/arcref.py`)
- Step 2.1 slice C: the summary opens with the arc and where the checkout stands, with a warning per ref holding commits HEAD lacks (`resume/arcwhere.py`)
- Step 2.2 slice A: the `arcs` step kind — open arcs on every ref with git-derived state; the shared scan batched to three git processes (1.5 s to 0.3 s)
- Step 2.2 slice B: the `recent_sessions` step kind — newest entries across arcs, from this checkout plus each open arc's bound branch; both views share one scan per summary
- Overlays suite 1590 to 1670 passed; mutation table 472 to 539 rows, run whole seven times, all caught; `st-resume` byte-identical under the previous engine in the five repos after every slice
- Both `.memories/QUICK.md` files brought up to date; the branch pushed twice

### Decisions Made

- User: T-154 (a) and (c) before step 2.1; the one-command close deferred to step 4.2
- User: the leftover-branch remedy goes into the refusals, worded as something to confirm with the user, never as automatic
- User, step 2.1: today's v1 step list made arc-aware (not a fixed arc section, not 2.3 first); the self-consistent ref is the copy to read
- User, AB-D24: the record's text decides what a commit id cannot, with the condition that keeps an undo refused
- User, step 2.2: the two views are new step kinds; the arc list reads every ref, recent sessions read this checkout plus each open arc's bound branch
- User: commit each verified slice of step 2.2 without asking; each push is still asked for
- Claude's choices are listed in the plan's 2.1 and 2.2 rows and under AB-D24, for the user to revisit

### Next

- Step 2.3 (resume.yaml v2, marked for the local coder) and 2.4 (the watch list) — only on the user's go-ahead
- Read the 2.1 and 2.2 Done notes first, for the choices the user has not ruled on
- T-154 (d), T-155 and T-156 are open; the LTG index is stale

### Gotchas

- A test added to an existing test file reddens older mutation rows — re-derive that file's rows before running the table; missed four times this session
- After a rename in `src/`, grep the mutation table for the old spelling — three anchors went stale
- A suite that passes on its first run proves nothing: show it red against the previous engine with `git archive HEAD` on `PYTHONPATH`
- Entry file names are zero-padded to three digits, so a sort-by-number test needs 999 and 1000
- The tasks file takes appends and checkoffs only: T-154's line still lists (a), (b), (c) as open
- The task ids in T-154's line are parts of one task — it is not checked off while (d) is open
