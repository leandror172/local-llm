# Session Log

**Current Layer:** Layer 5+ — session-tracking v12 (session arcs): Phase 0 steps 0.1–0.5 built on feat/session-arcs (unpushed), 0.6 next; oficina P3 parked on feat/p3-d10-freeze until adopted as the first arc
**Current Session:** 2026-11-24 — Session 142: Session-arcs v12 Phase 0, steps 0.1–0.5 built — goldens, rotation and harvest ported, one root resolver, one UTF-8 read/write path

---
## 2026-11-24 - Session 142: Session-arcs v12 Phase 0, steps 0.1–0.5 built — goldens, rotation and harvest ported, one root resolver, one UTF-8 read/write path

### Context

Resumed from s141's Next — the session-arcs build, Phase 0 — on `feat/session-arcs`, and built steps 0.1 through 0.5 over four days (2026-11-18 → 11-24), stopping before each step for the user's go-ahead. Two side-agent notes were verified before acting on them: one (a Windows pipe crash) led to the UTF-8 output fix; the other (the ASCII stand-in is stricter than Windows) matched where step 0.5 had already stopped.

### What Was Done

- feat(session-tracking): step 0.5 — one read path, one write path; UTF-8 on every I/O channel
- test(session-tracking): step 0.5 contract — fileio.py, the one read path and one write path (red)
- fix(session-tracking): st-resume and st-harvest write UTF-8 — they crashed on a Windows pipe
- feat(session-tracking): step 0.4 — one tracking-root resolver; AB-D10/AB-D11 decided
- docs(session-arcs): the local-coder gating method, from 0.2/0.3 — and pin harvest's err.write fix
- docs(tasks): T-144 — second docstring deletion scored scope 5/5 (two of two)
- feat(session-tracking): step 0.3 — st-harvest, the in-process harvest port
- test(session-tracking): step 0.3 contract — harvest.py skeleton + flipped goldens (red until the port lands)
- docs(tasks): T-145 — audit which past oficina runs passed on T-143's vacuous gate
- test(session-tracking): pin step 0.2's inline fixes — each fails on the coder's delivery
- feat(session-tracking): step 0.2 — rotation runs in-process; the handoff no longer runs bash
- test(session-tracking): step 0.2 contract — rotation.py skeleton + python goldens (red until the port lands)
- test(session-tracking): session-arcs step 0.1 — golden characterization of harvest + rotate; AB-D8 decided
- Not in a commit: `st-harvest` installed (`uv tool install --editable --force overlays/session-tracking`, user-approved); the live checks — `st-harvest` byte-identical to the bash on llm, `resume.sh` exit 0 in all five repos after 0.4, the real `st-resume` byte-identical under the ASCII stand-in once llm's two bash `run:` steps are set aside
- Three oficina runs, all verdict 1: `z3-ueE6b6OIMIQ3qy9LCaA` (rotation), `dHPtw961IuhpCEDlCQOM9A` (harvest), `YfurkCaCMcgOqn2erTKIoQ` (fileio) — each verified by re-running the goldens, never by `tests_passed`

### Decisions Made

- AB-D8 (user): the ports FIX the two data-loss defects the 0.1 goldens pin (an unterminated final line; a commit body quoting a handoff becoming the boundary) and KEEP the three cosmetic ones
- AB-D9 (user): harvest's no-boundary fallback lists `--first-parent --no-merges` too — it fires in none of the five repos; on a PR-built repo plain `-n 20` is plausible noise, first-parent is visibly stale noise
- AB-D10 (user): a v1 register refuses any non-default tracking root, until register v2 (Phase 1)
- AB-D11 (user): a configured root value — empty means unset, a leading `~` is expanded, a relative path is refused
- Step 0.5 grew on purpose: reads and subprocess decoding changed with the writes (writes alone would double-encode non-ASCII text on Windows); the one argv-encoding crash under the ASCII stand-in is a simulation artifact (PEP 529) and was NOT fixed

### Next

- Session-arcs build, Phase 0 step 0.6 — the store seam (Claude-built): prove by test the orchestrator never assumes `tracking_root == project_root`; then 0.7, the thin `.sh` wrappers
- Follow the plan's gating method for every local-coder step (test_cmd from the worktree root with `--rootdir=.`; header diff first; re-run the goldens; a test per inline fix; the verdict via `run_result`)
- P3 stays PARKED on `feat/p3-d10-freeze`: its next handoff waits for arcs, or takes `s143` by hand — this session is `s142`
- Housekeeping: 10 `oficina-run-*` branches in llm (the user's call); LTG index stale; the two s141 probe folders in `~/workspaces/tmp`

### Gotchas

- oficina's test gate passes VACUOUSLY when `test_cmd` cds into a subproject: pytest reports rootdir-relative paths, `scope_of` calls every failure out of scope, and baseline-failing keys are subtracted (T-143) — run pytest from the worktree root with `--rootdir=.`
- The local coder deletes a MODULE docstring in edit mode — 3 of 3 runs, whatever the brief says — and the judge scores it scope 5/5 (T-144); diff the header against the contract first
- My own test failed a correct delivery (a non-ASCII `-c` script under an ASCII locale) and oficina blamed the model with `auto_verdict: 0` — false FAILS pollute the corpus too (T-145)
- A harsher-than-real stand-in must have its failures SORTED: the ASCII locale ASCII-encodes command lines, Windows passes UTF-16 — fix only the channels Windows shares
- `Path.expanduser()` RAISES RuntimeError for an unknown `~user` (Python 3.10) — it reached the CLI as a traceback until caught
- The mutation tool's variant filter was keyed on the MUTATED file instead of the test file — a correlate, which silently dropped a plain test of a port file; found because T-10 drifted
- `rtk git log` drops merge commits — every merge-shape measurement ran git through Python `subprocess`
- The overlay KNOWLEDGE's hf-space copy is gitignored: re-sync it with `cp -p`, it never commits
