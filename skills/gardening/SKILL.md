---
name: gardening
description: Fixes accumulated low-urgency notes at their shared root cause. Use when the garden lane has several related notes or as periodic maintenance. Not for urgent bugs, model changes or unused guides (review-usage).
---

# Gardening

1. `python skills/collect-signals/scripts/signal_queue.py list --lane garden`, then find the few causes behind the notes.
2. Fix each cause as high on this list as possible:
   1. a type, schema or assertion that makes the mistake impossible
   2. a check in `rules/checks.py` or a value in `project.toml`, with a test that rejects the bad case and accepts the good one
   3. a script in the relevant skill
   4. a sentence in a rule or skill, removing another
3. Mark the notes: `signal_queue.py resolve <ids> --by "<fix>"`
