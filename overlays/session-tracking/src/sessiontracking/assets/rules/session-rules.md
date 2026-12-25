## Sessions across days

Session-tracking keeps a project's work across sessions, through the `st-*` commands and two skills.

- When the user asks to resume, continue or pick up earlier work, or names an arc (a named line of work), use the `session-resume` skill. When they wrap up, use `session-handoff`.
- When you reach for one of them and the skill is not installed, an `st-*` command is not found, or it says the project is not tracked: tell the user and go on without it. Do not install anything or start tracking unless they ask.
- Record a session's work with `session-handoff`, not by editing the tracking files. `resume.yaml` and `handoff/registry.yaml` are configuration: edit them when the user asks. A tracking file changed by hand must be committed before the next handoff: tell the user.
