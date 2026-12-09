# Session Log

**Current Layer:** Layer 5+ — session-tracking v12 (session arcs): Phases 0–2 built and pushed on feat/session-arcs, the Phase 2 Exit run (27 reading-guide rows over four homes; the split dry run); Phase 3 (the external store) waits for the user's go-ahead; oficina P3 parked on feat/p3-d10-freeze until adopted as the first arc
**Current Session:** 2026-12-09 — Session 150: Session-arcs v12 — the Phase 2 Exit RUN, T-159 ruled (27 guide rows over four homes), the split dry-run tool, and log_next shows an arc's Next

---
## 2026-12-09 - Session 150: Session-arcs v12 — the Phase 2 Exit RUN, T-159 ruled (27 guide rows over four homes), the split dry-run tool, and log_next shows an arc's Next

### Context

Resumed on `feat/session-arcs` with the Phase 2 Exit waiting on the user's go-ahead and on T-159's ruling. The user gave the go-ahead, asked for subagents to do the coding (each briefed with the files to read and reporting memory suggestions for the main session to judge), and freed the advisor for the session-arcs work.

### What Was Done

- feat(session-tracking): log_next shows an arc's Next region (`891cb9e`)
- test(session-tracking): the split dry run — the Phase 2 Exit's measurement (`abde65c`)
- docs(session-arcs): the Phase 2 Exit run — T-159 ruled, 27 rows over four homes (`b6a7107`)
- docs(memories): the Phase 2 Exit — the split dry run, an arc's Next, generate_code's Python route (`91a23e8`)
- docs(memories): session 150 — the Phase 2 Exit run, in the repo's quick memory (`26ef045`)
- T-159 measured before anything was proposed: today's 25 guide rows paired against the file October measured (`36aa48a`) — 18 byte-identical, 5 edited with no change of audience, 2 new — so two rows needed a ruling, not 25
- The expected counts (P3 25, session-arcs 18, any other arc 16, no arc 16) were written into the plan before any run, then met in `st-resume`'s output on a scratch schema-2 rendition of llm
- Both subagent builds were re-derived by the main session: the suite, the real run byte for byte, two negative controls on real content (a moved row exits 1; the unsplit live guide is refused), four mutations of its own; and for the second build the previous-engine comparison (22 of 28 red), the five-repo comparison and the whole mutation table (594/594)
- This handoff splits the live guide's first row in three and files T-160 to T-162
- Overlays suite re-measured for the status region: 1950 (package 1868 with 21 skipped, ref-indexing 9, installer 73)

### Decisions Made

- User: the s143 row on tests that run a shipped script is SHARED (rejected: a developing-session-tracking row in the session-arcs arc)
- User: "Session arcs — build v12" is SPLIT IN THREE — an arc row and a developing-session-tracking row in the session-arcs arc, one new shared row (rejected: the whole row in the arc; two rows and the shared rules in the status notes)
- User: the dry run is a KEPT TOOL with tests (rejected: a one-off scratch run; a scenario test plus a one-off measurement)
- User: this handoff splits the row in the live guide, so the tool runs on the live repository from now on
- User: under an arc `log_next` shows the arc's Next (rejected: leaving the bare heading; skipping the step under an arc)
- User: file T-160, T-161 and T-162; add the session paragraph to the repo's quick memory
- User: the advisor may be called in the main session without asking while the session-arcs work is in progress; subagents keep their advisor — a rule forbidding it after one unconfirmed safeguard stop was undone
- Claude's choices, revisit freely: `log_next`'s `role:` names the arc's Next role, and a role that is not arc-scoped is a config error whether or not an arc is named (rejected: a new option beside `role:`; the register designating each arc's Next role); the tool lives beside `mutate_goldens.py`; the split table's arc keys `SA` and `XA` are placeholders; the dry run's stand-ins (digests as entry summaries, the watch list whole and shared, every step titled)

### Next

- Phase 3 (the external store), only on the user's go-ahead — read the Phase 3 table, then the Phase 2 Exit paragraph and its three dated notes
- Run `overlays/scripts/split-dryrun.sh --split docs/plans/session-arcs-split.yaml` after any change to the reading guide's rows; a new row needs an entry in the table, and its home the user's ruling
- The Exit notes' "Claude's choices" still await rulings; T-160, T-161 and T-162 are filed

### Gotchas

- `generate_code` routes Python to the 8B persona unless `model=` names another — three calls went there by omission and scored 1 / 0 / 0 with four or five functions each
- A subagent's filled verdict blocks are not captured from its final message; relayed from the main session's final message, all five landed
- A subagent was stopped by a safeguard right after announcing an advisor call and lost its whole report; its work was intact and every check could be re-run from the tree — the cause is not confirmed
- An arc's entry holds no Next: a schema-2 resume.yaml whose `log_next` names no arc-scoped role shows none, and now says so
- The split table names status digests by session number (140, 145 to 149): trimming those from the status region makes the dry run refuse
- Six of the 28 new `log_next` tests pass on the previous engine too; only the mutation rows show those can fail
