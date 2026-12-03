# CLAUDE.md

This file provides guidance to Claude Code when working with code in this repository.

<!-- overlay:ref-indexing v4 -->
## Reference Indexing Convention

Rules in this file may include `[ref:KEY]` tags pointing to detailed reference material
stored as `<!-- ref:KEY -->` blocks in `*.md` files.

**To look up a ref:** `.claude/tools/ref-lookup.sh KEY` — prints that section.
Run with no args to list all known keys.
**To check integrity:** `.claude/tools/check-ref-integrity.py` — finds broken `[ref:KEY]`
tags and malformed blocks across the repo.

### Two-Tier Notation

| Tier | Notation | When to Use | How to Resolve |
|------|----------|-------------|----------------|
| **Active reference** | `[ref:KEY]` | Agent needs this content during work | `ref-lookup.sh KEY` |
| **Navigation pointer** | `§ "Heading"` | Background reading, archive, rationale | Open the file, find the heading |

Use `ref:KEY` for content agents need at runtime. Use `§ "Heading"` for background or
archive navigation. Do not use `ref:KEY` for content that is only occasionally needed.

### Hard Requirements When Modifying Files

1. **New ref blocks** — wrap with `<!-- ref:KEY -->` / `<!-- /ref:KEY -->`; one concept
   per block; never wrap an entire file in one block
2. **New `[ref:KEY]` tag in CLAUDE.md** — add a corresponding block somewhere in `*.md`
3. **New scripts/tools** — add to `.claude/index.md` under the scripts/tools table
4. **New files of any kind** — add to `.claude/index.md` under the appropriate table

The full indexing convention (examples, block format, § pointer usage) is documented in
`.claude/index.md` under the "Indexing Conventions" section.
<!-- /overlay:ref-indexing -->

<!-- overlay:session-tracking v11 -->
## Resuming Multi-Session Work

**On session start:** run `.claude/tools/resume.sh` — outputs current status, last session's Next, the pre-session reading guide, key files, active decisions, and recent commits in ~80-100 lines.
**What it prints is config, not code.** Edit `.claude/resume.yaml` to reorder, retitle, filter, or add sections. A `region:` step names a role in the handoff register, so renaming a `ref:KEY` updates both what resume reads and what the handoff writes, in one edit. Use a `run:` step for anything the overlay does not model.
For deeper context: `ref-lookup.sh current-status` | `ref-lookup.sh active-decisions` | `ref-lookup.sh quick-pointers` | `ref-lookup.sh user-prefs`
**Knowledge index:** `.claude/index.md` maps every topic to its file location. [ref:resume-steps]

## Workflow Rules (HARD REQUIREMENTS)

1. **DO NOT proceed to the next phase automatically** — Always wait for explicit user permission
2. **Step-by-step configuration** — Build config files incrementally, explaining each setting
<!-- /overlay:session-tracking -->

## Project Workflow Rules (HARD REQUIREMENTS)

These are additional to the overlay rules above.

1. **Explanatory mode active** - Use "Explanatory" output style with Insight boxes
2. **Licensing compliance** - When using or referencing external code/projects, always check and honor their license. If a license requires attribution, add it. Track attributions in `docs/ATTRIBUTIONS.md`.
3. **Technology conventions** - Before making technology choices (language, framework, tooling), check `ref:patterns-index` for established conventions.

## Project Resume Pointers

This repo is the session-tracking overlay's home, but it consumes the overlay like any other
repo: `resume.sh` and the handoff both read the INSTALLED register,
`.claude/handoff/registry.yaml`. The overlay source (`overlays/session-tracking/files/registry.yaml`)
is the authoring and distribution copy — edit it there, then copy it in. Nothing checks that the
two agree: `--verify` checks that the copy's LOCATORS resolve, not that it matches the source (a
per-repo register may differ by design, T-82) — compare them with `cmp`. (Until 2026-07-09
resume read the source through a `registry:` key in `.claude/resume.yaml` while the handoff read
the copy — removed in `241d69ff`, because the two could silently diverge.)
For deeper project context: `ref-lookup.sh layer4-status` | `ref-lookup.sh bash-wrappers`

## Troubleshooting Approach

1. **Ask what's been tried** before suggesting solutions
2. **Check prior context** — read session logs and handoff files first
3. **Propose before executing** — explain intent for diagnostic commands with side effects

## Environment Context

- **Claude Code runs in:** WSL2 (Ubuntu-22.04) natively
- **Ollama/Docker run in:** WSL2 (Ubuntu-22.04)
- **sudo commands:** Cannot run through Claude Code. Ask the user.
- **API endpoint:** `http://localhost:11434` — use `/api/chat` with `stream: false`, not CLI
- **Port 11434:** Native and Docker Ollama cannot run simultaneously
- **Sensitive data:** `.claude/local/` (gitignored)

## Repository Purpose

Local AI infrastructure on RTX 3060 12GB: multiple specialized models, benchmarking, MCP integration with Claude Code, agent personas.

## Key Technical Facts

- **12GB VRAM** — 8B models: 32K ctx; 14B models: **32K ctx** (probed 2026-05-30 with `q8_0` KV; deepseek-coder-v2:16b at 24K); `OLLAMA_KV_CACHE_TYPE=q8_0` enabled in systemd override [ref:model-selection]. **Host-VRAM-dependent, not absolute (T-90, session 118):** the RTX 3060 also drives the Windows desktop — ~2.8–3 GB is held by host apps (NVIDIA overlay ~1 GB, Chrome, `dwm`), so realistic free VRAM is **~9 GB, not 12 GB**. A 14B at 32K needs nearly the whole card, so it partially offloads to CPU RAM when the desktop is busy — this is contention, NOT KV-quant drift (q8_0 verified active). Levers: route long work to `submit_run` (async), disable NVIDIA overlay/ShadowPlay (~1 GB), or drop interactive `num_ctx` to 16–24K. [ref:kv-quant-vram-contention]
- **Never install Linux NVIDIA drivers in WSL2** — uses Windows driver's `libcuda.so`
- **Flash Attention** enabled (`OLLAMA_FLASH_ATTENTION=1`)
- **Models (VRAM-only):** Qwen2.5-Coder-7B (4.7GB), Qwen3-4B-q8 (4.4GB), Qwen3-8B (5.2GB), Qwen3-8B-q8 (8.5GB), Qwen2.5-Coder-14B (9.0GB), Qwen3-14B (9.3GB), DeepSeek-R1-14B (9.0GB), DeepSeek-Coder-V2-16B (8.9GB) [ref:personas]
- **Models (hybrid VRAM+RAM):** Qwen3-30B-A3B (19GB MoE — 12GB VRAM + ~7GB RAM; expect ~10-20 tok/s, Ollama MoE offload has known perf issues)
- **Future candidates:** Qwen3.5-35B-A3B (24GB, released 2026-02-24, too new + tight memory fit); Qwen3-Coder-30B (19GB, code-specialized MoE, same size as 30B-A3B)
- **Performance:** 63-67 tok/s (Qwen2.5-7B), 51-56 tok/s (Qwen3-8B), 32 tok/s (Qwen3-14B), ~10-20 tok/s (Qwen3-30B-A3B hybrid est.)
- **Qwen3 thinking:** Use API `think: false` (default off; `/no_think` doesn't work) [ref:thinking-mode]
- **Structured output:** Always use `format` param for JSON — 100% reliable, no speed penalty [ref:structured-output]
- **Benchmarks:** Always invoke via bash wrappers (`lib/run-*.sh`), never `python3` directly [ref:bash-wrappers]
- **LTG post-commit hook (`check` mode):** after each commit, if the `ltg/` topic index lags the working tree, git prints one line `LTG: index stale — N changed, M added, K removed (…)`. It is **non-destructive** — check mode only reports; it never auto-refreshes and never fails a commit. Converge manually with `cd ltg && ./run-refresh.sh --repo-root ..`. Behaviour is set by `ltg/config.yaml` `triggers.on_commit` (`off`|`check`|`refresh`, re-read each commit); manage the hook with `uv run ltg-hooks status|install|uninstall` from `ltg/`.

## Documentation Rules (HARD REQUIREMENTS)

When creating or modifying files:
1. **New scripts/tools** — add to `[ref:bash-wrappers]` in `.claude/index.md`
2. **New runtime-relevant doc sections** — wrap with `<!-- ref:KEY -->` / `<!-- /ref:KEY -->` blocks; one concept per block [ref:indexing-convention]
3. **New files of any kind** — add to `.claude/index.md` under the appropriate table
4. **§ vs ref:KEY** — use `ref:KEY` for content agents need at runtime; use `§ "Heading"` for background/archive navigation pointers [ref:indexing-convention]

## Git Safety Protocol

For destructive git operations: explain → backup → dry-run → execute → verify. [ref:git-safety]
Use `git worktree` for parallel branch work. [ref:git-worktrees]

**Never bulk-stage.** Do not run `git add -A`, `git add .`, or `git add --all` — they sweep
unrelated pre-existing untracked files into the commit. Stage explicit paths
(`git add path/a path/b`), or `git add -u` for tracked-file modifications only. Enforced by the
`PreToolUse` guard (`.claude/hooks/guard-git-add-all.py`) + the `block-bulk-git-add` hookify rule.

## Local Model Usage (Layer 5+)

When working on Layer 5 (expense classifier) and beyond, **try local models first** for
code generation tasks. This generates training data for future distillation.

**Use `mcp__ollama-bridge__generate_code` or `mcp__ollama-bridge__ask_ollama` for:**
- Boilerplate Go code (structs, interfaces, simple functions, test stubs)
- Simple Python utilities and scripts
- Straightforward transformations (parsing, formatting, serialization)

**After receiving `generate_code` or `ask_ollama` output, record a verdict — in the block form below.**

Verdict scale: 2 = accepted · 1 = improved · 0 = rejected

- `2` — used as-is (note the prompt that worked)
- `1` — used with modifications (note what changed and why)
- `0` — not usable (note the failure reason: logic error / wrong API / off-task)

**The verdict MUST be written as this exact block — it is machine-captured, and no other
shape is stored.** After each judgeable call a `PostToolUse` hook injects the template
pre-filled with the right `call_id`; fill in the three placeholder lines and leave the rest:

```
[VERDICT call_id=<the id the hook gave you>]
verdict: 2
reason: <one line>
est_claude_tokens: <number>
[/VERDICT]
```

A `Stop` hook scans the turn for filled blocks and appends them to `calls.jsonl`. **Prose
verdicts are not captured** — writing `2 — ~300 est. Claude tokens saved` instead of the block
means the judgment is discarded. That mismatch cost ~90% of the corpus between 2026-03 and
2026-07 (T-105: `docs/findings/verdict-coverage-collapse-2026-07-21.md`). If no template was
injected, the call was not judgeable (or could not be identified) — write nothing.

**For `est_claude_tokens`, do NOT read files or write code to compute it:** mentally apply
`(chars in your prompt + chars in response) / 4`. Rough is fine; the log records exact values
automatically (`claude_tokens_est`, `prompt_eval_count`, `eval_count`) for later analysis.

**Judgeable calls are `generate_code` and `ask_ollama` only.** `summarize`/`translate`/
`classify_text` are not judged — a 0/1/2 *quality* verdict is not meaningful there. oficina runs
are judged **per-run on the finished deliverable**, not per internal iteration.

**Cold-start timeouts are not verdicts.** Retry; record nothing.

**When output is imperfect:** Classify by defect type / fix scope / prompt cost — not line count. [ref:local-model-conventions]

**Do NOT use local models for:**
- Architectural decisions or multi-file reasoning
- Security-sensitive code
- Tasks requiring understanding of large context (>400 tokens of output needed)

Every call is automatically logged to `~/.local/share/ollama-bridge/calls.jsonl`
(prompt, response, model, latency). The (prompt, local_response, your_verdict) pattern
is the raw material for future DPO fine-tuning.

## Current Status

- **Layers 0-4:** Complete (archived in `.claude/archive/`). Full roadmap: `.claude/plan-v2.md` (10 layers).
- **Active layer:** See `ref-lookup.sh current-status` for live state.

<!-- rtk-instructions v2 -->
# RTK (Rust Token Killer) - Token-Optimized Commands

## Golden Rule

**Always prefix commands with `rtk`**. If RTK has a dedicated filter, it uses it. If not, it passes through unchanged. This means RTK is always safe to use.

**Important**: Even in command chains with `&&`, use `rtk`:
```bash
# ❌ Wrong
git add . && git commit -m "msg" && git push

# ✅ Correct
rtk git add . && rtk git commit -m "msg" && rtk git push
```

## RTK Commands by Workflow

### Build & Compile (80-90% savings)
```bash
rtk cargo build         # Cargo build output
rtk cargo check         # Cargo check output
rtk cargo clippy        # Clippy warnings grouped by file (80%)
rtk tsc                 # TypeScript errors grouped by file/code (83%)
rtk lint                # ESLint/Biome violations grouped (84%)
rtk prettier --check    # Files needing format only (70%)
rtk next build          # Next.js build with route metrics (87%)
```

### Test (90-99% savings)
```bash
rtk cargo test          # Cargo test failures only (90%)
rtk vitest run          # Vitest failures only (99.5%)
rtk playwright test     # Playwright failures only (94%)
rtk test <cmd>          # Generic test wrapper - failures only
```

### Git (59-80% savings)
```bash
rtk git status          # Compact status
rtk git log             # Compact log (works with all git flags)
rtk git diff            # Compact diff (80%)
rtk git show            # Compact show (80%)
rtk git add             # Ultra-compact confirmations (59%)
rtk git commit          # Ultra-compact confirmations (59%)
rtk git push            # Ultra-compact confirmations
rtk git pull            # Ultra-compact confirmations
rtk git branch          # Compact branch list
rtk git fetch           # Compact fetch
rtk git stash           # Compact stash
rtk git worktree        # Compact worktree
```

Note: Git passthrough works for ALL subcommands, even those not explicitly listed.

### GitHub (26-87% savings)
```bash
rtk gh pr view <num>    # Compact PR view (87%)
rtk gh pr checks        # Compact PR checks (79%)
rtk gh run list         # Compact workflow runs (82%)
rtk gh issue list       # Compact issue list (80%)
rtk gh api              # Compact API responses (26%)
```

### JavaScript/TypeScript Tooling (70-90% savings)
```bash
rtk pnpm list           # Compact dependency tree (70%)
rtk pnpm outdated       # Compact outdated packages (80%)
rtk pnpm install        # Compact install output (90%)
rtk npm run <script>    # Compact npm script output
rtk npx <cmd>           # Compact npx command output
rtk prisma              # Prisma without ASCII art (88%)
```

### Files & Search (60-75% savings)
```bash
rtk ls <path>           # Tree format, compact (65%)
rtk read <file>         # Code reading with filtering (60%)
rtk grep <pattern>      # Search grouped by file (75%)
rtk find <pattern>      # Find grouped by directory (70%)
```

### Analysis & Debug (70-90% savings)
```bash
rtk err <cmd>           # Filter errors only from any command
rtk log <file>          # Deduplicated logs with counts
rtk json <file>         # JSON structure without values
rtk deps                # Dependency overview
rtk env                 # Environment variables compact
rtk summary <cmd>       # Smart summary of command output
rtk diff                # Ultra-compact diffs
```

### Infrastructure (85% savings)
```bash
rtk docker ps           # Compact container list
rtk docker images       # Compact image list
rtk docker logs <c>     # Deduplicated logs
rtk kubectl get         # Compact resource list
rtk kubectl logs        # Deduplicated pod logs
```

### Network (65-70% savings)
```bash
rtk curl <url>          # Compact HTTP responses (70%)
rtk wget <url>          # Compact download output (65%)
```

### Meta Commands
```bash
rtk gain                # View token savings statistics
rtk gain --history      # View command history with savings
rtk discover            # Analyze Claude Code sessions for missed RTK usage
rtk proxy <cmd>         # Run command without filtering (for debugging)
rtk init                # Add RTK instructions to CLAUDE.md
rtk init --global       # Add RTK to ~/.claude/CLAUDE.md
```

## Token Savings Overview

| Category | Commands | Typical Savings |
|----------|----------|-----------------|
| Tests | vitest, playwright, cargo test | 90-99% |
| Build | next, tsc, lint, prettier | 70-87% |
| Git | status, log, diff, add, commit | 59-80% |
| GitHub | gh pr, gh run, gh issue | 26-87% |
| Package Managers | pnpm, npm, npx | 70-90% |
| Files | ls, read, grep, find | 60-75% |
| Infrastructure | docker, kubectl | 85% |
| Network | curl, wget | 65-70% |

Overall average: **60-90% token reduction** on common development operations.
<!-- /rtk-instructions -->