# Session Log

**Current Layer:** Layer 5+ — session-tracking v12 (session arcs) — Phases 0–2 built; Phase 3 (the external store) begun, step 3.1 (st-tracking init --external) and step 3.4 slice A (the handoff against an external store) built and pushed on feat/session-arcs; next 3.4 slice B (st-arc), then slice C (st-resume), 3.2, 3.3 and the Exit; oficina P3 parked on feat/p3-d10-freeze until adopted as the first arc
**Current Session:** 2026-12-09 — Session 151: Session-arcs v12 — Phase 3 begun — st-tracking init --external (3.1) and the handoff against an external store (3.4 slice A); AB-D25; tests adopt the executable-spec style

---
## 2026-12-09 - Session 151: Session-arcs v12 — Phase 3 begun — st-tracking init --external (3.1) and the handoff against an external store (3.4 slice A); AB-D25; tests adopt the executable-spec style

### Context

Resumed on feat/session-arcs after session 150. The user's "continue the session tracking changes work" was confirmed as the go-ahead for Phase 3 together with four rulings (AB-D25). Coding went to Opus subagents, one slice at a time; the main session measured first, wrote the briefs, reviewed each delivery and re-ran every count.

### What Was Done

- Measured before anything was proposed: every launcher run once against a tracking root outside the project, and `git init --separate-git-dir` in the cases `init` meets — both recorded in AB-D25
- feat(session-tracking): st-tracking init --external (step 3.1) — `src/sessiontracking/store/` (`layout.py`, `init.py`, `cli.py`); the review's finding fixed in a second round (another repository's linked work tree was adopted)
- docs(session-arcs): Phase 3 begun — AB-D25, row 3.4, step 3.1
- feat(session-tracking): the handoff runs against an external store (step 3.4, slice A) — two git adapters, `store/usable.py`, `store/ownership.py`, run directories in the clone's git folder; three review findings fixed in a second round
- docs(session-arcs): step 3.4 slice A, the test-style ruling, a proposed row 4.7
- Package suite 1868 → 2005 passed (21 skipped); mutation table 594 → 670, all caught — both run by the main session after each slice
- The brief for slice B (`st-arc`) written, with the conventions stated as requirements: `.claude/local/session-arcs-phase3/briefs/3.4-B-st-arc.md` (git-ignored)

### Decisions Made

- AB-D25 (user, four rulings): a new row 3.4 and the order 3.1 → 3.4 → 3.2 → 3.3; under an external root the run directories live in the clone's git folder; the conflict-copy check runs for every schema-2 repository; `init` creates or adopts and takes a flag for the rest
- User: session-tracking's tests adopt the executable-spec style — new test files first; the older files are a separate task
- User agreed that step 3.2's detection is built inside 3.4's handoff slice: the handoff cannot run safely against a root that is not a usable store
- User: the standing local-model rule holds; a mid-task "finish it directly" was only to free the GPU and finish that job
- A brief states the conventions as requirements and the report answers them — the user asked whether briefs covered this, and they had only listed documents to read
- Claude's choices, recorded in the plan as revisitable: `init` refuses a clone that tracks in-repo and a pointer that names another existing folder; look-alike folders are refused by structure, not by a marker; the store check runs after a register that loads and before reporting one that does not
- The proposed row 4.7 (the starter schema-2 config a new store needs) is NOT ruled: the question was asked and no answer is on record

### Next

- Step 3.4 slice B, `st-arc` against an external store — dispatch the written brief (`.claude/local/session-arcs-phase3/briefs/3.4-B-st-arc.md`) with the day's baseline: 2005 passed, 21 skipped; 670 rows
- Then slice C (`st-resume`, which still crashes under an external root), what is left of 3.2, 3.3, the Exit
- Ask the user to rule on the proposed row 4.7 (who seeds a new store's register: `init` or `install`)
- T-164 and T-165: the test-style ruling's backlog; T-166 to T-170 filed
- `st-tracking` is not on PATH until `uv tool install --editable overlays/session-tracking` is re-run — the user's call

### Gotchas

- The user rejected a command for containing `rm -rf ./*`: scratch work takes a fresh `mktemp -d -p /mnt/i/workspaces/tmp` folder and nothing is deleted, in commands or in scripts
- `git init --separate-git-dir` silently joins two folders given one git-data path and moves the history when re-run with another — the facts are in the package's KNOWLEDGE.md, hazards section
- The same hazard had two doors: `init` refused another repository's work tree while a pointer set by hand could still name it, and the handoff staged
- A subagent must be told the conventions as rules; listing the documents did not bind it, and the main session had not read them either
- The previous-engine run needs HEAD's `src`, `pyproject.toml` and `tests/conftest.py` unpacked together — conftest's launchers point at `tests/../src`
- The mutation table's redirected log is block-buffered: "533 of 670" stood for minutes while the run advanced
- `my-python-q3-14b` answered HTTP 500 three times as the second model; briefs now name `my-python-dsc16`
- Scratch folders left in place under `/mnt/i/workspaces/tmp`: `st-phase3-probe`, `st-init-probe.*`, `st-31*`, `st-34a*`
