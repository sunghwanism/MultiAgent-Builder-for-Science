# Research

- Start each cycle with a fresh search within the intent's `tries`. Score tries on a part of the training data, a holdout or folds, and keep validation for confirming the one chosen config, trained again on all of the training data. If the human set a time limit per run, look for a cheaper training step first so every later try can benefit from it. Try an optimizer change, regularization, data handling and architecture at least once each before tuning any one of them. Then combine what helped. Log every try with its kinds, config, split, seconds and metric, including failed and killed tries. Report measured improvements you left out and the kinds you did not try.
- Search for the best result, not the first gain. Before the next idea, look at what the best config still gets wrong. Re-score the best few configs on several seeds or folds and choose by the mean. Stop when three different new ideas in a row do not help.
- Run search tries in parallel up to `budget.parallel_experiments` when the machine has room. Compare only tries that ran under the same load.
- A leftover one-seed lead below the minimum gain over the current best is too small to spend confirmation runs on.
- Test one frozen change per hypothesis. A bundle is one change, and a causal claim needs a part varied alone. Write what is held fixed, and log every run.
- Save every run artifact, including checkpoints, metrics and logs, under `paths.runs` inside the target project. Record the run directory with `hypothesis.py run --artifacts`. For comparisons, use only artifacts identified by the run log and never glob the filesystem.
- Confirm the chosen config on unused seeds paired with the human's unmodified command run in full on samples that no try was scored on. Report the confirmation result and the exploration config and run counts when applicable. Label shorter or equal-steps baselines as secondary.
- Say in the answer whether someone other than the builder reviewed the result.
- Judge the primary metric together with its guardrails, never alone.
- Fix the cause of a failure. Loosening a threshold, dropping bad samples or switching to a slow path needs the human's agreement.
- Preflight before every full run, however small the compute budget is.
- Keep the test split closed until after the verdict.
- Long or GPU work runs as an asynchronous job. Read logs and metrics yourself instead of asking the human to paste them.
