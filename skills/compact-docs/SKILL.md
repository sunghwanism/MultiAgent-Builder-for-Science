---
name: compact-docs
description: Compacts the conversation into docs/themes, one file per theme, keeping only what belongs to each theme. Use when the human asks to compact, save or summarize the conversation, before the context is compacted, or at the end of a long session.
---

# Compact to docs

Sort first, then compact each theme on its own. Never summarize the whole conversation at once.

1. `python skills/compact-docs/scripts/transcript.py outline` prints the unsaved turns of the latest session and names the other sessions that have some. Read those with `outline --session <id>` when the human asks for more than this conversation.
2. List the themes and the turn numbers of each. A theme is a subject someone would look up later, such as "attention kernel" or "data splits". A turn can serve two themes. Leave out turns that serve none.
3. Use the absolute themes directory printed by `outline`. Compare with the files there and reuse an existing theme when it fits.
4. For one theme at a time, read only its turns with `transcript.py pick --session <id> --turns 3,8-12`. Use `_template.md` in that absolute directory to write or update `<theme>.md` there.
   - keep decisions with their reason, facts with their evidence, constraints, and open questions
   - drop greetings, detours, tool output and anything the code already shows
   - when a new decision replaces an old one, rewrite the old line
5. Check each line against its sources. Record each session and turn range under Sources as `- <session>: turns 3,8-12`.
6. If installed, run `capture-requests` and `review-usage` and group their questions. Rerun `outline` and report the themes saved and the sessions and turn ranges still unsaved, including those skipped on purpose.

For a very long conversation, give each theme and its turn numbers to its own subagent for steps 4 and 5. Use Claude's `/compact-themes` if installed.
The script masks common key formats. Remove any other secret or personal detail yourself.
