---
name: session-handoff
description: "End a work session in a project tracked by session-tracking: records what was done, what was decided and what is next, so that another session can go on. Use when the user wraps up or says they are done for now."
---

The tracking files are the handoff. You decide what they say; the commands do the rest: dates, numbers, places, the commit, the way back when something fails.

1. **Draft.** `st-handoff --draft`, with `--arc <name>` when the session worked on an arc. It refuses when a handoff could not be made now, and says what to do first. If it says the project is not tracked, say so and stop: do not start tracking unless the user asks. Read the `warnings` of this answer and of each later one: a warning is not a refusal — deal with it, or tell the user.
2. **Edit the file it names.** Fill the entry: its title (`session_title`, at the top), a one-paragraph summary, what was done (the commits are there: add what they do not show, take out what is not this session's), the decisions with their reasons, the gotchas, and what is next — the `next` slot, or on an arc the arc's Next region. In each region below change only what this session changed — a region you leave alone stays as it is. If the user said what this handoff should stress, the summary opens with it and the entry gives it the most room.
   - A digest or a list that grows: add the new, take out what is no longer true, and read the region's other lines for what this session made stale.
   - A finished task: its id in `checkoffs`, one that the answer lists as open. New tasks: show them to the user first; file those they confirm as lines of the task block that ends the file, `- [ ] <id> <what>` — the first takes the id the answer gives, the next count on from it.
   - Never write a block marker, not even in a quotation: name the block in words.
3. **Stage, then promote at once.** If `git status` shows a file of the project already staged, tell the user before staging: it would go into the handoff's commit. `st-handoff --payload "<file>"`, with the `--arc <name>` and the `--amend` the draft was made with; then `st-handoff --id <handle>`. A refusal says whose error it is and what to do: follow it; where it offers to restore, remove or abandon something, ask the user first. `internal_tool_bug` is not yours: report it and do not write the file again.
4. **Report** what was recorded, and which changes of the project are still not committed. Ask before committing them. Start no new work.

Something missed afterwards — a task, a tick: `st-handoff --draft --amend` (with `--arc <name>` on an arc), then step 3.
