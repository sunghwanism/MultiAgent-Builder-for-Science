---
name: hypothesis-log
description: Records each hypothesis, what was run for it and how it turned out, in docs/hypotheses. Use before the first run of any experiment, after every run, and to conclude. Also use to look up what was tried before.
---

# Hypothesis log

Run `python skills/hypothesis-log/scripts/hypothesis.py <command>`. Use the script for changes to the generated `INDEX.md`.

1. **Explore on training holdouts or folds.** `explore --batch <name> --config <config> --split <name> --kind <kind> --seed <n> --seconds <n> --metric <score>` appends a try and prints config and run counts and required kinds still untried. The default ceiling is 40 distinct configs, and zero disables it. Recording a try over the ceiling exits with an error. Re-score the best few and choose by the mean. Re-scores do not count toward the ceiling. Repeat `--kind` for bundles. Use `--outcome failed|killed` when applicable and omit the metric if missing.
2. **Open.** `new --title --claim --change --held-fixed --refuted-if --baseline --baseline-command --baseline-seconds`. Give the measured score, seconds and command of the human's unmodified command run to completion or to the stated per-run budget. With a budget, use `--baseline-ends-by-itself` if the command stops earlier. Link the frozen config with `--exploration <batch>:<try>` and `--confirm-split <name>` when there was a search. If confirmation reuses scored samples, give a reason with `--same-split <reason>`. The selected config needs three completed tries on distinct seed and split pairs. Use `--untried <reason>` for an over-ceiling batch or missing re-scores or required kinds. The metric and limits come from the intent. Override the metric with `--primary name:direction:minimum_gain`.
3. **Record every run.** `run <id> --did <what ran> --stage smoke|search|confirm --seed <n> --artifacts <dir> --metrics <file>`. Use paths relative to the target project and keep the metrics files in the run directory. The JSON `metrics` object holds the primary metric and each guardrail. For a run without metrics, use `--outcome failed|killed` and optionally `--evidence <log>`.
4. **Confirm** the frozen config on samples no try was scored on and on unused seeds, following any recorded same-split exception. Pair each scored `confirm` run with the unmodified baseline on the same samples and seed using `--baseline-metrics <file>`. Use the seed count in the intent.
5. **Conclude.** `conclude <id> --verdict supported|refuted|inconclusive --result --lesson`. The script reports the paired evidence and exploration counts. Claim a cause only for a part varied alone. Record an independent reviewer with `--reviewed-by <who>` or later with `review <id> --by <who> --text <finding>`.
6. Record observations with `note <id> --text <note>`. After the verdict, use `test <id> --text <metrics and evidence>`.

The plan freezes at the first run. Open a new hypothesis if the change moves.
