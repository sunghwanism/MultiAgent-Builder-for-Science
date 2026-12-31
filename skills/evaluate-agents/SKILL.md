---
name: evaluate-agents
description: Checks whether the skills, rules and hooks work and whether each change to them helped. Use after adding or changing a skill, rule or hook, when a skill fires at the wrong time or not at all, or when the human asks if the agent setup is any good. Not for how often parts are used (review-usage) or for model results (model-review).
---

# Evaluate the agents

Scripts are in `skills/evaluate-agents/scripts/`.

1. `inspect_parts.py` finds dead paths, rules that match no file and hooks that fail on a sample edit. Fix these first.
2. **Does it fire?** Put 4 or more requests in `skills/<name>/evals.toml`: `should` holds real requests from past sessions that need the skill, `should_not` near misses that belong elsewhere. `triggers.py <name> --cli claude` asks the CLI once per request. This uses quota, so tell the human how many calls it makes first. Codex and Antigravity do not record reliably which skill fired: there, check in a test run whether the agent followed the steps.
3. **Does it help?** Give the same task to two fresh agents, one told to follow the skill and one without it. For an edited skill, compare with the old text. Let a third agent, which does not know which is which, judge the resulting files and quote evidence. Name any check that both would pass anyway.
4. Record every agreed change before making it:
   `changes.py open <name> --part <skill or rule> --why "<evidence, session#turn>" --expect "<what will be different>"`
5. `changes.py due` lists changes old enough to judge. Look in the sessions since then for the expected difference, then
   `changes.py close <name> --verdict kept|reverted --result "<what was seen>"`. With no visible difference, prefer the shorter text. Revert only after the human agrees.

Do not change the requests in `evals.toml` in the same step as the skill they test.
