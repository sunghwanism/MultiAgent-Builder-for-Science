---
name: run-team
description: Starts the agents of team.toml in herdr panes, gives them work and collects their answers. Use when work is handed to another agent CLI such as Codex or Antigravity, when a team member is blocked or out of quota, or when the human asks who is working on what.
---

# Run the team

`python skills/run-team/scripts/team.py <command>` drives herdr. It needs `HERDR_ENV=1`; outside herdr, tell the human to start `herdr` in the project first.

1. Write the plan in one table and show it: each phase, its agent, what it hands over, and the check that ends it. One agent writes at a time.
2. `start <name>` opens a pane beside this one, in the project folder, and starts the agent with its model.
3. Put the task in a file: goal, files it may change, what done means, what to answer. Then `send <name> <file>`, which waits for the agent to settle.
4. `read <name>` shows the answer. Check the claims that matter against the files yourself.
5. `status` lists every member. For one that is `blocked`, show the human its screen and let them answer; never approve a dialog for them.
6. When an agent is out of quota, `start <name> --fallback` starts its replacement. Send the same task file, plus what the first agent had finished.

Work by one member is reviewed by another. Close a pane only when the human asks.
