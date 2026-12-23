# Session Log

**Current Layer:** Layer 5+ — session-tracking v12 (session arcs) — Phases 0–3 BUILT; Phase 4 — 4.1 M1 landed, 4.2 and 4.3 BUILT; order M2's --verify → 5.1 → 5.2 (AB-D38), then 4.4–4.6 and the Phase 4 Exit; oficina P3 parked on feat/p3-d10-freeze until adopted as the first arc
**Current Session:** 2026-12-23 — Session 167: Session-arcs v12 — steps 4.2 and 4.3 BUILT and pushed — the two skill texts (`67c8809`, AB-D40) and the rules text (`b1fa62f`, AB-D41), each draft followed as worded against the landed engine before it was placed

---
## 2026-12-23 - Session 167: Session-arcs v12 — steps 4.2 and 4.3 BUILT and pushed — the two skill texts (`67c8809`, AB-D40) and the rules text (`b1fa62f`, AB-D41), each draft followed as worded against the landed engine before it was placed

### Context

A new conversation after `/clear`, on session 166's Next. The user asked first for what was left and what was next, then gave the word for step 4.2's two texts, beginning with a check of the draft sentences; later, with the 4.2 landing ordered, the working instructions of the session: the advisor free to use; subagents (their model and effort the main session's choice) do the tasks and the coding, each scoped and told what to read, the code standards and the memory files among it, with memory suggestions as part of their output for the main session to judge; workflows when worth it.

### What Was Done

- **The skills' drafts FOLLOWED as worded, by the main session** (`.claude/local/session-arcs-phase3/reports/4.2-18-draft-texts-check.md`; six scratch worlds, the engine unpacked from HEAD): of 30 sentences 3 were false as worded — the stage needs the `--arc` and the `--amend` its draft was made with; the amend line the same; a project file already in the index rides into an in-repo handoff's commit (T-150) — and 5 incomplete or misleading (an uncommitted tracking file only WARNS at the draft and no sentence named `warnings`; the entry's required slots; where a new task goes; "follow it" over a remedy that restores a file; a sentence `--out` made untrue). Then the other direction: the 59 statements of today's skill, each once.
- feat(session-tracking): the session-handoff and session-resume skill texts (step 4.2; AB-D40) — `67c8809`. Before it: both frontmatters parsed with a control; the candidate's install placing the approved bytes in both harnesses' folders (the base engine's differ); Codex, asked without a model, listing both skills with their descriptions whole.
- docs(session-arcs): step 4.2's two texts placed (67c8809); AB-D40 — the stage's flags and the staged file mended by wording — `8c0e85f`.
- **Step 4.2's table: 1524 of 1525.** XU12 showed one test red beyond its set in the whole run at ten workers. The stop condition told to the user had fired, so the landing went back to them; XU12 was caught by exactly its set in five re-runs (three alone and one ten-wide on the candidate, one on a copy of HEAD); landed on the user's "Yes", the count written as it ran.
- **Step 4.3's draft measured by three Opus agents:** one RAN the paragraph in scratch worlds (`.claude/local/session-arcs-phase3/reports/4.3-0-run-report.md`), one READ the code, the tests and the saved harness pages (`4.3-0-read-report.md`), neither seeing the other; the main session read both whole and then sent a cross-checker with the leads from that reading (`4.3-0-crosscheck.md`, § 5 = the facts). A crude suite run named the one fixture that moves (3530 passed, 1 failed).
- feat(session-tracking): the rules text, and a not-tracked sentence in the handoff skill (step 4.3; AB-D41) — `b1fa62f`. Built by a fourth Opus agent on a written contract (`.claude/local/session-arcs-phase3/reports/4.3-1-build-report.md`), sent back once: the fixture `and_the_block_edited` takes the MIDDLE word of the text it is given and is shown red under a check that compares only the block's first lines, and under one that compares only its last. The ruled paragraph was run through the measuring agent's own instrument (108 rows equal; older blocks replaced where they stand). Suite 3531 passed, 23 skipped; table 1525 of 1525.
- docs(session-arcs): step 4.3's rules text placed (b1fa62f); AB-D41 — the paragraph, the handoff skill's sentence, the table's stop rule — `2203a75`, with the package memory: every agent's memory suggestions judged and applied. Pushed; the remote ref equals the local head. docs(memories) `9efdc13` after it is NOT pushed.
- No agent was stopped: four agents, about 1.2M subagent tokens. The real home (the global rules file, the installed handoff skill, `~/.codex`, `~/.agents`) was compared before and after each of them: as it was.

### Decisions Made

- **AB-D40 (user, 2026-12-22):** the stage's flags and the staged project file are mended by WORDING, not by the engine (the refusal that advises "or drop the block" becomes a task; T-150 stays open); the two texts approved whole. Claude's, told: no sentence for a schema-1 repository (the user: "only llm will use before migration, and only on continuing session tracking work"); the focus sentence kept as what a focus does, with no `argument-hint` (the user passed a focus "only very few times").
- **AB-D41 (user, 2026-12-23, "Yes to all" of five):** the paragraph as proposed (`.claude/local/session-arcs-phase3/4.3-proposal.md`); the handoff skill gains "If it says the project is not tracked, say so and stop: do not start tracking unless the user asks."; `st-resume --region` is not named in the rules text; **the table's stop rule — a row that drifts once and is caught by exactly its set when the rows of its test file are re-run at the same width does not stop a landing, the count written as it ran**; land, commit, push.
- **Filed on the user's word:** T-234 (the stage's refusals on an arc), T-235 (XU12), T-236 (latent-topic-graph's rule inside its block, before 5.4). Six more candidates are in the status region's Next bullet, for the user's word.

### Next

- **The `--verify` part of slice M2** — the overlay installer and `--verify` accept a schema-2 repository (plan row 4.1, "Owns from 1.2") — on the user's word; then 5.1, 5.2 (T-224 ruled for llm and T-232 built before it), then 4.4 to 4.6, the Phase 4 Exit, 5.3 to 5.5.

### Gotchas

- **A text is checked by FOLLOWING it:** each sentence run as worded, the wording the engine asks for beside it as the arm that must say the opposite; a text written before the engine it describes did not survive it, twice.
- **A stop rule told to the user binds when it fires, whatever the merits** — and is asked for BEFORE the long run it could end (AB-D41 (4)).
- **A drift a solo run cannot reproduce:** re-run the rows of that test FILE at the same width; a row's log keeps the names of the red tests and no pytest output, so the cause stays unfound (T-235).
- **A grep that prints the dependency can be read past:** the line that renames `resume.sh` was on screen the day before the crude suite run named it.
- **A fixture re-derived from a text is tried under the partial drifts its test's name claims to catch, from both ends:** the first word missed one, the last word the other, and ten sampled rows were caught under all three.
- **Read the diff of what a documentation script wrote:** `str.capitalize()` lowercased a row's name in the package memory.
- **Under the default install the rules paragraph and the skills are read apart** — a sentence a reader needs where a project is not tracked belongs in the skill's own text.
