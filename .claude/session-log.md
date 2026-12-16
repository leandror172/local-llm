# Session Log

**Current Layer:** Layer 5+ — session-tracking v12 (session arcs) — Phases 0–3 BUILT; Phase 4 — T-171 and row 4.7 landed, steps 4.1 and 4.6 measured, ruled (AB-D34) and begun as `st-tracking install`; oficina P3 parked on feat/p3-d10-freeze until adopted as the first arc
**Current Session:** 2026-12-16 — Session 163: Session-arcs v12 — row 4.7 LANDED — a store `init` creates starts with its register and files; step 4.1 measured and ruled (AB-D34) — `st-tracking install` will do the installing; the mutation table 1180 of 1180

---
## 2026-12-16 - Session 163: Session-arcs v12 — row 4.7 LANDED — a store `init` creates starts with its register and files; step 4.1 measured and ruled (AB-D34) — `st-tracking install` will do the installing; the mutation table 1180 of 1180

### Context

A new conversation after `/clear`, on session 162's Next. The user's word mid-task: the advisor is free to use; subagents do the tasks and the coding, not Fable, scoped, told what to read (the code standards and `.memories` included), their memory suggestions judged by the main session. Ultracode on.

### What Was Done

- **Row 4.7 LANDED (`ced3eb5`):** `st-tracking init --external` puts a register, `resume.yaml`, `context.md` and `tasks.md` into a store it CREATES, in its first commit — never into one it adopts, never under `--fresh-history`; an interrupted creation is finished by the same command. With it T-216 (what `init` says next is chosen by what the store holds) and T-183 (`st-resume`'s two git steps without a shell: a project path with a space had printed "(no commit)" over a history).
- **How it went:** the main session wrote the four starter files and ran their whole cycle first; the suite on a CRUDE seed named the 16 tests that move before the contract was written; one Opus builder; two reviewers split by question and a verifier who re-ran all 14 findings; one mender; one checker. **One defect of the change:** under a global git ignore of `*.md` a creation failed for ever. The verifier's `git add --force` made `init` pass and the NEXT command fail, so it was mended at its root (a new store's own `.gitignore` takes `*.md` and `*.yaml` back) — and the checker then showed that the same two lines beside a user's own un-hide their files: they go into a NEW `.gitignore` alone.
- **The numbers, all the main session's own runs on the tree that landed:** the suite on a copy 2952 passed, 23 skipped; the mutation table 1180 of 1180, whole; the in-repo replay 24 of 24 and six repositories' `st-resume` identical; a built wheel holds the four files, and none without the package-data line.
- **Step 4.1 MEASURED** by three agents apart (one ran the installer in eight kinds of repository, one read it, one asked Codex without a model) and a fourth who re-ran the eight claims the rulings rest on. Run today in a migrated repository the installer writes five v11 files into `.claude/`, and its own `--verify` then turns green. The baseline on the real repositories found a SIXTH one on v11 (`job-test/anomaly-detector`).
- `st-tracking install` is BUILT in a scratch copy, NOT reviewed and NOT landed (`/mnt/i/workspaces/tmp/st-41.AMlsgn/work`; as a patch over row 4.7 in `.claude/local/session-arcs-phase3/candidates/4.1-1-install/`): the package `sessiontracking/install/`, 76 tests, rows IN1–IN45 all caught; Codex lists each skill once and reads the rules block it writes; its report lists 14 choices beyond the contract, for the main session and the user.

### Decisions Made

- **The user's (AB-D34), five:** a new in-repo repository gets `.tracking/`, schema 2; the skill stays one copy in the home folder per harness, so 4.2's must work under both schemas; with no `--harness` the rules files are the record (a record file is left to T-83); `st-tracking install` installs for both profiles and the overlay installer calls it — the user's own question, against Claude's first proposal, which would have left two programs writing one skill file; `anomaly-detector` is finished and is not in 5.4's list.
- **Raised by the user for the migration:** the other repositories hold several lines of work that are arcs in all but name, some stopped midway with no handoff. Measured and written into the plan's Phase 5, to be ruled before 5.2: oficina's fits `st-arc adopt`; career-search's take turns on `master`, and the engine allows one open arc per branch. Three options noted, none weighed.
- **Claude's, told:** the starter has no watch list; `init`'s finishing re-run answers `adopted`; `ref_lookup`'s shell call is filed, not mended.

### Next

- **`st-tracking install` (steps 4.1 + 4.6, slice M1): see its state above.** Read `briefs/4.1-1-install-build.md` and its report, then review it as row 4.7 was (two questions, a verifier, a checker for the mends), the whole suite and table after the last change of `src/`, and land it on the user's word.
- Then slice M2 (the overlay installer recognizes the repository and calls it; `agent_targets` deleted), 4.2 (the two skills, for both schemas) and 4.3 (the rules section): `assets/` holds stand-ins for both texts until then.
- **Before 5.2:** the ruling on lines of work already open (plan, Phase 5), starting from `tools/open-lines.sh`.
- **Not pushed:** the commits of sessions 160 to 163.

### Gotchas

- **A mend is judged by the NEXT command,** not by the one that failed.
- The permission check gives "no verdict" when a hook rewrites a call, or when another call of the same response was rewritten: send a background run or a wheel build alone in its response, and write no `$(cat …)`.
- A notification of a finished workflow is cut in the middle: read the report files, never act on the notice.
- With `HOME` redirected, pytest needs `PYTHONUSERBASE`; with `TMPDIR` on `/mnt`, the tests about file modes fail.
