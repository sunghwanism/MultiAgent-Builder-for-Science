---
name: setup-project
description: Adapts this template to a real project by filling in the intent, paths, commands and cluster values. Use right after placing this folder in a project, when a script says a value must be filled in, or when paths or goals change.
---

# Set up a project

1. If this is `claude -p` or `codex exec`, say at the top of the first reply that approved settings can only be saved in an interactive session, and give the command that opens one. Run `python kit/doctor.py --no-run-test`. Before approval, read the project and draft only in builder `docs/changes/`. Use existing timing evidence when available. Leave timed runs, baseline runs and project writes for after approval.
2. Define the headline baseline as the human's unmodified command run in full, using the candidate's split and seeds. Ask for a time limit only if the project or human has one. Use `budget.run_seconds = 0` when there is no limit. Inspect split overlap and checkpoint selection. Prefer improving the existing entry point.
3. In one approval request, show the goal and why it matters, metric and minimum gain, guardrails, non-goals, baseline and any stated budget, split problems and proposed fixes, each file to create or change by name, whether the original command benefits, parts and CLIs to install, outside tools to connect through the builder's `.mcp.json`, and expected minutes. Give one short reply that accepts every recommendation. Ask at most five questions, each with the wording every answer would write. Show exact protected text and wait for approval of each item.
4. Write the exact approved intent and project settings, including the `exploration.tries` ceiling. Ask again only if an answer needs wording you have not shown. Configure `team.toml` only if `run-team` was approved. `python kit/doctor.py --team <clis>` drafts the lead, role and fallback settings. Keep credentials in environment variables.
5. Apply the agreed project changes and adapter (`kit.case.Case` with one small real batch and the actual training optimizer or a factory taking model parameters). Build the Obsidian map and code guide with `map-project` and the agreed goal. Run the installer from the builder for the approved parts, turn on the privacy check with `git config core.hooksPath .githooks`, and run the doctor until it prints `ready`.
