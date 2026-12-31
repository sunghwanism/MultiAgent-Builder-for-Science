import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

import torch

from kit import project

VISIBILITY = ["ROCR_VISIBLE_DEVICES", "HIP_VISIBLE_DEVICES", "CUDA_VISIBLE_DEVICES"]


def visibility_problems(env: dict[str, str]) -> list[str]:
    runtime, hip, cuda = (env.get(name) for name in VISIBILITY)
    problems: list[str] = []
    if hip is not None and cuda is not None and hip != cuda:
        problems.append(f"HIP_VISIBLE_DEVICES={hip} but CUDA_VISIBLE_DEVICES={cuda}")
    inner = hip if hip is not None else cuda
    if runtime and inner:
        count = len(runtime.split(","))
        outside = [i for i in inner.split(",") if i.strip().isdigit() and int(i) >= count]
        if outside:
            problems.append(
                f"ROCR_VISIBLE_DEVICES leaves {count} devices, renumbered from 0; "
                f"HIP index {','.join(outside)} does not exist"
            )
    return problems


def architectures() -> list[str]:
    if not shutil.which("rocminfo"):
        return []
    listing = subprocess.run(["rocminfo"], capture_output=True, text=True, check=True).stdout
    return re.findall(r"^\s*Name:\s+(gfx[0-9a-f]+)\s*$", listing, re.MULTILINE)


def main() -> int:
    found = architectures()
    environment = dict(os.environ)
    problems = visibility_problems(environment)
    if torch.version.hip is None:
        problems.append("this PyTorch build has no HIP support")
    if not found:
        problems.append("rocminfo reports no GPU")
    if not torch.cuda.is_available():
        problems.append("PyTorch sees no GPU")
    if "HSA_OVERRIDE_GFX_VERSION" in environment:
        problems.append("HSA_OVERRIDE_GFX_VERSION hides the real architecture")
    required = project.setting("rocm.required_environment")
    problems += [f"{name} is not set" for name in required if not environment.get(name)]
    record = {
        "torch": torch.__version__,
        "hip": torch.version.hip,
        "architectures": found,
        "devices": [torch.cuda.get_device_name(i) for i in range(torch.cuda.device_count())],
        "visibility": {name: environment.get(name) for name in VISIBILITY},
        "problems": problems,
    }
    print(json.dumps(record, indent=2))
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
