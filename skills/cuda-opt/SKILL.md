---
name: cuda-opt
description: Speeds up GPU model code through a measured loop of profile, one change, numeric check and benchmark. Use for slow training or inference, high VRAM use, mixed precision, torch.compile, fused attention, Triton or CUDA kernels. For AMD-specific failures use amd-rocm.
---

# CUDA optimization

No measurement, no optimization. Scripts are in `skills/cuda-opt/scripts/`.

1. Open a hypothesis with `--primary latency_ms:minimize:<gain>` or a memory metric.
2. Measure: `bench.py --label <before> --mode train|infer --items-per-step <n>`
3. Find the limit: `summarize_profile.py --label <before>`
   - launch: fewer, larger ops, `torch.compile`, no Python or `.item()` inside the step
   - memory: layout, `contiguous`, fused ops, smaller dtype, fewer copies
   - compute: fused attention, lower precision, a better kernel
   - out of VRAM: activation checkpointing, then batch size
4. Apply one technique, as a new case function next to the reference.
5. `equivalence.py --reference <module:function> --candidate <module:function> --hypothesis <id>` compares outputs and gradients.
6. `bench.py --case <module:function> --label <after>` with the same settings, then `accept.py --hypothesis <id> --before <before> --after <after> --change "<technique>"`.
7. Keep the change only if it passes. Then return to step 3, since the limit has moved.

Look up the current PyTorch, Triton or CUDA documentation before writing a kernel.
