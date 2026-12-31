# Multi-agent builder

This folder builds and maintains the agent team of the project around it. The project is the folder that contains this one (`target.root` in `project.toml`). No research happens here: agents work in the project, and their skills, rules and hooks are made here.

## Cycle

| Step | Skill | Result |
|---|---|---|
| 0. Environment | `python3 kit/check_env.py` | services logged in; herdr and graphify installed, Obsidian included by default |
| 1. Set up | `setup-project` | goal in `intent/`, paths and commands in `project.toml` |
| 2. Install | `tailor-template` | chosen parts, written into the project for each CLI |
| 3. Work | `run-team` | agents in herdr panes, started in the project |
| 4. Learn | `compact-docs`, `capture-requests` | themes, and habits worth a skill, rule or memory |
| 5. Check | `review-usage`, `evaluate-agents` | what is unused, broken or not helping |
| 6. Improve | `add-part`, then step 2 again | an agreed change, recorded and judged later |

For step 0, ask which services to use if unspecified. The script detects the system. If the human declines Obsidian, pass `--no-obsidian` on every check and installation. Stop at `environment: ready` for environment-only requests.

For project setup, run `python kit/doctor.py`. Unless it prints `ready`, begin at step 1.

## Map

| Path | Holds |
|---|---|
| `intent/intent.toml`, `project.toml` | the project's goal, and its paths, commands and settings |
| `team.toml` | which CLI and model plays each role, with a fallback |
| `skills/`, `rules/`, `.claude/agents/` | the only source of every part |
| `skills/tailor-template/parts.toml` | every part, its layer and what it needs |
| `template/` | text and policy written into the project |
| `kit/` | shared code; `kit/clis/` writes each CLI's format |
| `docs/custom/`, `docs/changes/` | habits seen, and changes made with their outcome |

## Always

- Edit the source here, never the installed copy in the project.
- Before editing Python read `rules/code.md`; before editing docs, skills or rules read `rules/documents.md`.
- `core` parts work for any project and never need a `research` part.
- Use a skill's script before writing your own. Extend the script when it falls short.
- Save, change or delete skills, specs, rules or memory only after the human agrees to exactly that. Show the exact text or files and let them answer each item separately. Silence, a general "go on" or a yes to something else is not consent. If they cannot answer now, put the proposal in your reply and change nothing.
- Choose model and effort for each delegated task with `assign-model`.
- When a mistake happens twice, prevent it with a type, check or script. Prose comes last.
- Finish with `python rules/check.py` printing `rules: clean`.
- Before every push, `python rules/privacy.py` must print `privacy: clean`. Fix what it finds, also in unpushed commits; never skip it.

Run commands inside the environment of this folder (`uv run ...`).
