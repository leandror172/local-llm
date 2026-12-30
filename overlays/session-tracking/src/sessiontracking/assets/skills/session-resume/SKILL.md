---
name: session-resume
description: "Start or resume work in a project tracked by session-tracking: shows where things stand and what comes next. Use when the user asks to resume, continue or pick up earlier work, names an arc, or asks which arcs exist."
---

Asked only which arcs exist: run `st-arc list`, say what it shows, and stop.

1. Run `st-resume --out`, or `st-resume <arc> --out` when the user names an arc (`st-arc list` shows the names). If it says the project is not tracked, say so and stop.
2. The summary is in the file the answer names, not in what the command printed. Read that file to its end, in parts: the answer lists its sections and their lines.
3. Tell the user in a few lines: where things stand, what is next, and every `!` line the answer ends with. An arc whose branch is not the one checked out: say so, and leave the switch, or the bind, to them — this skill changes no tracked file.
4. When the summary has a section on what to read first (a reading guide), read what it names for the task at hand before starting it.
