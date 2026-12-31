---
name: coding-for-model
description: Implements and confirms one frozen model change. Use when a hypothesis is open and code or config must change. Not for choosing hypotheses (orchestrator) or judging them (model-review).
---

# Coding for model

1. Read the hypothesis file. Make the one change it names, and keep what it holds fixed.
2. Put code where `rules.places` in `project.toml` says and new numbers in a config. Give new config fields defaults or a migration so older runs still load.
3. `python skills/coding-for-model/scripts/preflight.py --hypothesis <id>` checks repeatability, gradient flow and overfitting one batch. Have the adapter pass the real training optimizer to `kit.case.Case`, preferably as a factory taking the model parameters. Preflight reports the optimizer and its learning rates and labels the Adam fallback when the adapter omits it. Pass preflight before any full run.
4. Confirm the frozen config on unused seeds and validation samples that no try was scored on, unless the plan records a same-split exception. Log every run. Open a new hypothesis if the change needs retuning.
5. Run `python rules/check.py` until clean, then hand over the confirmation evidence.

Queue unrelated problems with `signal_queue.py add --lane garden` if installed.
