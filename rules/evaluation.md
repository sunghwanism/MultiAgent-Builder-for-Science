---
paths:
  - "**/eval/**"
  - "**/*_eval_only.py"
  - "**/tests/**"
---
# Evaluation and tests

- Training code never imports evaluation code or data.
- Score search tries on training holdouts or folds. Confirm on validation samples that neither training nor tuning has seen.
- A test must be able to fail. Check behavior: gradients reach every parameter, one batch can be overfit, masks hide the future, a symmetry holds.
- Time GPU work only with `skills/cuda-opt/scripts/bench.py`.
