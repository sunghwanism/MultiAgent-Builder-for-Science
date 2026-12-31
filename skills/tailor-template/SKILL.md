---
name: tailor-template
description: Chooses the skills, rules, agents and workflows a project needs and installs them there for each agent CLI. Use when the human describes a project or task the agents should fit, after a part changed, or when an installed copy differs from its source. Filling in goals and paths is setup-project.
---

# Fit the agents to the project

Scripts are in `skills/tailor-template/scripts/`. `tailor.py` knows every part and what it needs; `install.py` writes the chosen ones into the project.

1. Read the task. Look at the project's code and data for what it does not say, such as the hardware, the cluster and whether models are trained at all.
2. `tailor.py list` shows the parts. Choose one when a step of this project would use it, and be able to name that step. "Might be handy" is a reason to leave it out, since the source stays here.
3. `install.py plan --keep <parts>` adds what they need and prints every file it would create, change or remove in the project.
4. Show the human that list: each chosen part with the step that uses it, what was left out and why, and anything you were unsure about.
5. **Install only after a yes to this exact plan:** `install.py apply --keep <parts>`. If the plan changes, ask again.
6. When it stops at a file, someone else wrote or edited it. Show the difference. A good edit goes into the source here first; then the human decides about the file.
7. After a source changed, `install.py status` lists what is out of date and `install.py apply` updates it.

The installer adds a marked block to `AGENTS.md`, `CLAUDE.md` and `.gitignore`, and adds its entries to each CLI's settings. Everything else in those files stays as it was. `kit/clis/README.md` lists what each CLI cannot do and what the human must trust once.

To remove a part from this folder for good, use `tailor.py plan --drop <parts>`, then `apply` with the same list after a yes, and fix the mentions it prints.
