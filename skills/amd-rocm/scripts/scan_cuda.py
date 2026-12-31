import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from kit import project

SUFFIXES = {".py", ".pyx", ".c", ".cc", ".cpp", ".h", ".hpp", ".cu", ".cuh", ".cmake", ".txt"}
SUFFIXES |= {".toml", ".cfg", ".sh", ".yml", ".yaml"}
ASSUMPTIONS = {
    r"\bnvcc\b|CUDAExtension|find_package\(CUDA|enable_language\(CUDA": "CUDA-only build",
    r"#include\s*[<\"]cu(da|blas|dnn|pti)|\bcu(da|blas|dnn)[A-Z]\w+\(": "CUDA C or C++ API",
    r"\b(pynvml|nvidia_smi|nvidia-smi|cupy|pycuda|tensorrt|flash_attn|apex)\b": "NVIDIA extension",
    r"torch\.version\.cuda|cudnn\.": "NVIDIA-only PyTorch setting",
    r"\bTORCH_CUDA_ARCH_LIST\b|\bNCCL_\w+": "NVIDIA-only environment variable",
    r"(?i)\bwarp_?size\s*=\s*32\b|\b__shfl_\w+|\b__ballot": "warp size of 32 assumed",
}


def findings() -> list[str]:
    vendor = f"{project.setting('paths.kernels')}/cuda/"
    skipped = (vendor, "skills/", "kit/", "rules/", f"{project.setting('paths.runs')}/")
    found: list[str] = []
    for name in project.files(project.target()):
        file = project.target() / name
        if name.startswith(skipped) or file.suffix not in SUFFIXES or not file.is_file():
            continue
        for number, line in enumerate(file.read_text(errors="replace").splitlines(), start=1):
            for pattern, reason in ASSUMPTIONS.items():
                if re.search(pattern, line):
                    found.append(f"{name}:{number}: {reason}: {line.strip()[:100]}")
    return found


if __name__ == "__main__":
    results = findings()
    print("\n".join(results) or "no CUDA-only assumptions outside the vendor folder")
    raise SystemExit(1 if results else 0)
