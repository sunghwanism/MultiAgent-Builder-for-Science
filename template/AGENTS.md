## Agent team

The agents, skills and rules of this repository are maintained in `{builder}/`. Edit them there and install them again. The installer stops at a copy that was edited here.

- Goal, metric and limits: `{builder}/intent/intent.toml`. Paths and commands: `{builder}/project.toml`.
map-project|- Read `docs/code-guide.md` before changing code. Use `uv run --project "{builder}" python "{builder}/skills/map-project/scripts/map_project.py" recall "QUESTION"` from the project root.
run-team|- Start the agents in `{builder}/team.toml` with `run-team` in this project.
- Change skills, rules, specs or memory only after the human agrees to that exact text. Silence or a general "go on" is not consent.
- Use designated scripts to update generated files. Make manual changes to files covered by `ask_edit` or `deny_edit` only through the edit tool so the project's approval policy applies. If an edit is refused because nobody can answer, say that headless runs cannot approve it, show the exact proposed text, and direct the human to an interactive session.
compact-docs|- After a compaction, run `compact-docs` through its last step.
