---
name: assign-model
description: Chooses the model and effort (thinking level) for each task, based on how much judgment it needs and how costly an unnoticed mistake is. Use before delegating to a subagent, when a delegated task came back wrong or shallow, or when the human asks which model or effort fits a task.
---

# Assign model and effort

Scripts are in `skills/assign-model/scripts/`; the table is `skills/assign-model/routing.toml`.

1. Split the work first. One hard step should not put the whole job on an expensive model.
2. Rate the **judgment** each task needs:
   - `routine`: the steps are known, such as collecting, formatting or running a script
   - `scoped`: a clear goal with a few choices, such as one contained change
   - `open`: unknown cause or design, several steps that depend on each other
   - `frontier`: the hardest long tasks, or an `open` task that failed with full context
3. Rate the **risk**. `low`: a test, script or quick look would catch a mistake. `high`: it could pass unnoticed or waste GPU time.
4. `route.py pick --judgment <j> --risk <r>`, then use its model and effort: in Claude's Agent call, or in Codex by choosing the installed role that matches. Antigravity roles take a model tier only. When no role fits, start one with `run-team`. If it says to ask, ask the human first. Agent files hold a default for their usual task; override it when this task differs.
5. If the result is poor, find out why before spending more:
   - it lacked information: fix the prompt and keep the setting
   - it skipped checks or details: `route.py escalate --problem shallow --model <m> --effort <e>`
   - it had what it needed and still chose wrong: the same with `--problem wrong`
6. Once the result is checked, record it: `route.py log --agent <name> --judgment --risk --model --effort --outcome pass|fail`

For the main session you can only recommend: tell the human which model and effort to set in their CLI, and why.
Now and then run `route.py review`. It shows which rows fail often or could be cheaper. Change `routing.toml` only after the human agrees.
