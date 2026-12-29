---
handle: ARCS#1
title: Step 5.2 — llm migrated to .tracking/, and this arc opened
written: 2026-12-29T14:13:07-03:00
summary: |-
  llm's own tracking moved from `.claude/` to `.tracking/` under register schema 2, and this build became its first arc. The shared context keeps what every line of work needs; this arc took its two reading-guide rows, its part of the watch list and its Next. The 29 hand-written session digests left the status region, as ruled. The split rehearsal runs again (T-288).
---

### Context

The user's words: "let's continue the session tracking changes work"; then, on my "no past session becomes an entry", that the ruling is about this build's sessions alone and that the oficina P3 session that was never handed off should become an arc; then "yes" to a rehearsal that stops before any live file moves, and "yes" to the real run, up to an open pull request. The main session did all of it, with no agent. Steps 5.2 and 5.3 were rehearsed whole, twice, on a fresh clone; the scripts that made the change are the rehearsal's (`.claude/local/session-arcs-phase3/migration/`, git-ignored).

### What Was Done

- docs(session-arcs): step 5.2 done; 5.3 rehearsed; AB-D43 (3) is about this build's sessions
- chore(tracking): llm's tracking files move to .tracking/, register schema 2 (step 5.2)
- fix(session-arcs): the split table names no past session; an arc that names none gets one opening handoff (T-288)

### Decisions Made

- **An arc's rows leave the shared guide in the handoff that brings them to the arc,** so they are never in both places or in neither. P3's nine stay shared until step 5.3, as the design's "live case" has it.
- **The shared blocks keep their old keys** (`session-reading-guide`, `deferred-infra`), so everything that cites them still resolves.
- **The two v11 scripts that serve only the old log** (`rotate-session-log.sh`, `handoff-harvest.sh`) left llm; `resume.sh` stays, a shim over `st-resume`.
- **14 of the 124 files that name a tracking path follow the move;** the rest is history, plans, the package's v11 layout and its fixtures.
- **The session of 2026-09-08 is `P3#1`:** its documents say `s141`, another session's number on `master`; 25 mentions change at step 5.3.

### Gotchas

- **A table that names items of a rolling list breaks with no code change:** the split table named session digests, and each handoff drops the oldest (T-288).
- **P3 read from `master` shows its nine guide rows twice** from step 5.3 until its branch merges: the shared copy and the arc's.
- **A quoted title is kept with its quotes** by the handoff (T-134): write `session_title` bare.
- **This machine's clock steps back about 1.8 seconds, about twice a minute** (measured 2026-12-29): anything that orders by wall-clock seconds can fail now and then.
