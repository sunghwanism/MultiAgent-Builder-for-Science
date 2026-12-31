---
paths:
  - "**/kernels/**"
  - "**/*.cu"
  - "**/*.cuh"
---
# Kernels

- Prefer PyTorch ops, SDPA and portable Triton. Vendor code lives in `kernels/cuda/` or `kernels/rocm/` behind one dispatcher.
- The dispatcher asserts and logs the backend it picked. An unsupported dtype or op raises.
- Each kernel has a reference implementation and an equivalence report against it.
- Subgroup width, cache and memory differ between vendors. Constants tuned for one, such as warp size 32 or a block size, are measured again on the other.
