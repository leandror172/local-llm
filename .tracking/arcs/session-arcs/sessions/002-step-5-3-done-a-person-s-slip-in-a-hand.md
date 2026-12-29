---
handle: ARCS#2
title: Step 5.3 done; a person's slip in a hand-written line is refused in words (T-282 to T-284)
written: 2026-12-29T20:58:17-03:00
summary: |-
  The migration's pull request was merged and step 5.3 done: oficina's unrecorded session of 2026-09-08 is `P3#1` on `feat/p3-d10-freeze`. Then the slice the user had set between 5.2 and 5.4 (AB-D45): a handoff is refused when the file its number is counted from is no entry; malformed `checkoffs`, register roles and `resume.yaml` steps are refused in words, on schema 1 too; `session-resume` answers "which arcs exist". Package suite 3700 passed, 21 skipped; installer 183; mutation table 1717 of 1717 (1713 on the run; four expected sets corrected and those rows run again); six real repositories identical under the previous engine and this one.
---

### Context

The user's words: "yes, merge it and run step 5.3"; that the split dry run "can be useful for the other repos", and how to list the arcs; then "yes" to both rulings of AB-D45, and "yes" to the landing and to deleting one folder a checker had made in the home. Built by the main session in a scratch copy; one read-only Opus agent checked it twice, the only agent of the session, not stopped.

### What Was Done

- fix(session-tracking): a person's slip in a hand-written line is refused in words (T-282, T-283, T-284; AB-D45)
- fix(session-arcs): the split dry run waits out a clock that steps back
- docs(session-arcs): step 5.3 done; the arc's status and Next brought up to date

### Decisions Made

- **AB-D45** (the user's two rulings), in `docs/plans/session-arcs-build.md`.
- **Only the highest-numbered file of a `sessions/` folder is asked,** not every file: the first version stopped handoffs over a sync tool's copy of an older entry, which AB-D28 only warns of.
- **A role with no locator still loads for a command that reads no region** (`load_register(whole_roles=True)` where regions are read).
- **The split dry run is kept** for the other repositories (the user); its wait now outlasts this host's clock, which steps back about 1.8 s.

### Gotchas

- **Ask what happens to work in progress when the code changes:** a run staged by the previous version crashed the new one at promote; every test staged and promoted with one version.
- **Run the suite on a crude version first:** 210 tests moved, and the reason showed both rules were too broad.
- **The checker wrote in the real home:** `st-tracking init --external` puts git data under `~/.local/share` by default. A brief that lets an agent run it sets HOME, XDG_DATA_HOME and `--git-data`.
- **A stale-anchor scan before the table:** new code can repeat the text an older row is anchored on (DR30).
- **The mutation table's copies go on the Linux disk:** on `/mnt/i` a slow row took 4 to 7 minutes instead of one, the processor idle. `.claude/local/session-arcs-phase3/tools/mutate_rows.py` runs rows in parallel, one or all, and refuses `/mnt` (toward T-172).
- **Prefixes of the mutation table are one namespace:** `CS` and `HS` were taken; grep first.
