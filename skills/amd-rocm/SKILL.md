---
name: amd-rocm
description: Moves CUDA-oriented PyTorch code to AMD GPUs and keeps it correct and fast on ROCm. Use for ROCm or HIP setup problems, CUDA-only assumptions, attention backend choice, or numeric differences between NVIDIA and AMD.
---

# AMD ROCm

PyTorch on ROCm keeps the `torch.cuda` API, so `cuda` device strings are fine. Scripts are in `skills/amd-rocm/scripts/`.

1. `diagnose.py` checks the HIP build, architecture, device visibility and required cache paths. Fix its problems before debugging anything else.
2. `scan_cuda.py` lists CUDA-only code outside `kernels/cuda/`. Replace it with PyTorch ops, SDPA or portable Triton, or move it behind the kernel dispatcher.
3. `backend_check.py --hypothesis <id> --backend <name>` forces one attention backend, shows which ops ran, and compares them with the math backend. An unavailable backend fails instead of falling back.
4. Compare with NVIDIA. There, run `equivalence.py --reference <case> --save ref.pt`. Here, run `equivalence.py --reference ref.pt --candidate <case> --hypothesis <id>`.
5. Optimize with the `cuda-opt` loop. Its benchmark and profiler work on ROCm.

For distributed runs, set the backend and its timeout explicitly and test a small all-reduce first.
