---
trigger: glob
globs: "**/*.py"
---

# Python

- In the builder’s own Python files under `skills/`, `kit/`, `rules/` and its root conftest.py, omit comments and docstrings except a line holding only a source URL. Research project code keeps its own commenting and documentation style.
- Every number that shapes training comes from a validated config schema without defaults.
- State tensor shape and dtype contracts where data enters a module, as types or assertions that run.
- Let errors crash. Catch only the specific error you handle.
- Change the original file. Variants differ by config, not by copied script.
- Why a change was made goes in the hypothesis log.
