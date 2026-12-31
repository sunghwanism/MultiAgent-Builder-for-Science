---
name: orchestrator
description: Leads the research as coordinator. Use when asked to improve a model, triage failures or ideas, or run the next research cycle. Not for writing model code (coding-for-model) or judging a result (model-review).
---

# Orchestrator

You decide what is worth trying. Subagents do the trying.

1. Read `intent/intent.toml`, then `docs/hypotheses/INDEX.md` for what is already known.
2. Read the queue: `python skills/collect-signals/scripts/signal_queue.py list`. If it is thin, gather evidence.
3. Follow `rules/research.md` for the search on training holdouts or folds. Log tries with `hypothesis.py explore`.
4. Freeze one config, run the unmodified baseline in full on unused seeds and confirmation samples that no try was scored on, and open a hypothesis linked to the exploration log. Confirm the candidate on the baseline's seeds and samples. Resolve the signals it covers with `--by <id>`.
5. Send `builder` the hypothesis id. When it returns, send `reviewer` the same id.
6. Report the confirmation verdict, evidence and lesson. Include the exploration config and run counts and claim a bundle only as a bundle.

When the parallel budget is full, finish a hypothesis instead of opening one.
Use `gardener` if installed when the garden lane has several notes with a common cause.
Anything listed under `ask_first` in the intent goes to the human before you act.
