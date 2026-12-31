---
name: add-part
description: Adds a skill, agent, workflow or rule to this template and connects it everywhere it must be listed. Use when the human asks for a new capability, even if they do not say which kind.
---

# Add a part

1. Look for an existing part with the same purpose. Extend it instead of adding another.
2. Choose the kind: a procedure is a skill, separate work with its own context is an agent, a fixed sequence of agents is a workflow in Claude and written-out delegation steps for the others, and a check a script can make belongs in `rules/`.
3. Before asking, give the count of files requiring approval and say which sessions cannot save them (`claude -p`, `codex exec`). Show the exact text and get a yes for each file.
   If the session cannot ask, save only the full draft under builder `docs/changes/` and stop. Give one sentence to paste into an interactive session: “Open <draft path> and ask me to approve each file before applying it.”
4. Build it: a short `SKILL.md`, `scripts/` for fixed steps, `tests/` that can fail. Settings go in `project.toml` and `kit/testing/project.toml`.
5. Connect it: `skills/tailor-template/parts.toml` with its layer (`core` for any project, else `research`), the README, and the skills or hooks that should call it.
6. Run `python rules/check.py`, `inspect_parts.py` from `evaluate-agents` and the tests, then replay the requests it came from and compare with the earlier answers. Install the selected parts with `python skills/tailor-template/scripts/install.py apply`.
