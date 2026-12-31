---
name: review-usage
description: Reports how often each skill, rule, agent, workflow and spec was used, and asks the human which unused or needless ones to delete or change. Use after every compaction, together with capture-requests, or when the human asks what the agents actually use.
---

# Review usage

1. `python skills/review-usage/scripts/usage.py` counts uses in this project's transcripts and prints the report.
2. Study the `unused` and `rare` rows, then the `always loaded` rules, which cost the most and cannot be counted. Leave `too new` and `kept by choice` alone.
3. For each one, find out why. Search recent sessions for a moment when it should have applied:
   - there was one, and it was not used: its description or trigger is unclear, so propose a **change**
   - there was one, and the work went well without it: propose **deleting** it
   - there was none, but the project will need it, such as a safety check or a yearly task: propose **keeping** it
   - another guide covers it, or a script already enforces it: propose **merging** or deleting it
   - the text is out of date, or longer than it needs to be: propose a **change**
4. Show the report and each proposal's evidence, exact edits or deletions, and count of files requiring approval. Say that `claude -p` and `codex exec` cannot save them. Ask for each file separately.
   If the session cannot ask, save only the full draft under builder `docs/changes/` and give one sentence to paste into an interactive session: “Open <draft path> and ask me to approve each file before applying it.”
5. Do what was agreed, and record each change with `changes.py open` from `evaluate-agents`. `changes.py due` shows earlier changes that can be judged now:
   - delete: `python skills/tailor-template/scripts/tailor.py plan --drop <parts>`, show anything it adds, then `apply --drop <parts>` and fix the mentions it lists. For something that is not a part, delete the file and its mentions by hand.
   - keep: add the name to `usage.keep` in `project.toml`, so it is not proposed again
6. Finish with `python rules/check.py`, the tests, and `python skills/tailor-template/scripts/install.py apply`.

A low count is a reason to look, not a reason to delete. The report covers the sessions each CLI still keeps. Codex and Antigravity leave less evidence of skill use than Claude, so read a few of their sessions before calling a skill unused.
