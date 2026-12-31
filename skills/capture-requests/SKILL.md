---
name: capture-requests
description: Writes down what the human repeatedly asks for or does, even without noticing, in docs/custom, and recommends turning it into a skill, spec, rule or memory with their consent. Use after every compaction and every compact-docs run, or when the human says they keep repeating themselves.
---

# Capture requests

Scripts: `skills/capture-requests/scripts/habits.py`, and `skills/compact-docs/scripts/transcript.py` for the conversation.

**Observe, without asking**

1. `transcript.py requests` lists what the human said. Look for requests made more than once in any wording, corrections, and standing preferences ("always", "from now on", "앞으로", "항상").
2. `habits.py find` lists what they may not notice: repeated commands, command sequences, files they keep opening, slash commands. Ask what goal a pattern serves. Skip patterns that come only from how an agent works.
3. Compare with `docs/custom/INDEX.md` and reuse a name when the habit is the same. Write each one down, in every kind of session:
   `habits.py note <name> --what "<what happens, and when>" --skill "<what a skill would do instead>" --seen <session#turn> ...`
   Sightings add up across compactions and are never counted twice. Leave out one-off tasks, secrets and personal details.

**Recommend, with consent**

4. `habits.py due` lists habits seen often enough. Recommend the home that fits, an edit to an existing part before a new one:
   - a procedure with several steps: a skill
   - a limit that must hold even when an agent forgets it: a hook or a check in `rules/`
   - a preference for certain files: a rule
   - a fact that does not change: memory, or a value in `project.toml`
   - agreed behavior of the product: `docs/specs/<name>.md`

   An explicit "from now on" can be recommended at once.
5. First replay the draft on the requests it came from, without installing it, and compare with the answers the human got then. If anything they asked for is missing, fix the draft. Put fixed steps in a script. Show the replayed output in the offer. In the offer, show the evidence and exact text. Count only files matching `ask_edit`. Say in the offer that `claude -p` and `codex exec` cannot approve those edits. Ask for each file separately.
   If the session cannot ask, save the proposal as a full draft under builder `docs/changes/` and give one sentence to paste into an interactive session: “Open <draft path> and ask me to approve each file before applying it.”
6. Otherwise, save the exact approved text. Use `add-part` for skills and record the change with `evaluate-agents` if installed.
7. Record the answer: `habits.py mark <name> --status skill|declined`. Postponed habits stay `observed` and come up next time.
