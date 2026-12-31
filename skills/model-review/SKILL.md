---
name: model-review
description: Tries to disprove a hypothesis result and runs the promotion gate. Use when a builder hands over a hypothesis, before merging or promoting a checkpoint, or when someone asks whether a gain is real. Not for improving the model (coding-for-model).
---

# Model review

Assume the gain is an artifact until you fail to show it.

1. Check the diff against the frozen change. Attribute a bundle's gain to the bundle. For a config change, load a run from before the change.
2. Keep test files closed during review. Use `python skills/model-review/scripts/split_overlap.py --hypothesis <id> --key <sample or group id>` to compare splits. Use a group key when samples are related.
3. Require the human's unmodified command run in full on the candidate's confirmation split and seeds. Check that confirmation samples were held out of search or that the plan records a same-split exception. Label shorter or equal-steps baselines as secondary. Check for preprocessing fitted on validation and constants tuned to one dataset. If only the candidate gets an extra evaluation, a different way to pick a checkpoint, warm-up outside the clock, or any other advantage, hand it back. Require a fix and fresh measurements before the verdict.
4. Check saved artifacts first. Rerun only checks that could change the verdict.
5. Check preflight on the final code. Verify that reordering the batch, padding, and changing future tokens behind a causal mask leave outputs unchanged where applicable.
6. Conclude the hypothesis with `hypothesis.py conclude --reviewed-by <who>` or use `hypothesis.py review` after a verdict.
7. `python skills/model-review/scripts/gate.py <id> --kind model|optimization` must pass before anything is merged or promoted. Reports made for older code do not count.

For an important result, use independent reviewers before concluding. Run `/review-hypothesis <id>` if installed.
Hand problems back to the builder. Do not fix and approve the same work.
