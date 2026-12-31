import json

import pytest

FOLDER = "skills/amd-rocm/scripts"
ROCMINFO = """#!/bin/sh
echo '  Name:                    gfx90a'
echo '  Name:   amdgcn-amd-amdhsa--gfx90a'
"""


@pytest.mark.parametrize(
    ("env", "expected"),
    [
        ({"HIP_VISIBLE_DEVICES": "0", "CUDA_VISIBLE_DEVICES": "1"}, "but CUDA_VISIBLE_DEVICES=1"),
        ({"ROCR_VISIBLE_DEVICES": "2,3", "HIP_VISIBLE_DEVICES": "2"}, "HIP index 2 does not exist"),
        ({"HSA_OVERRIDE_GFX_VERSION": "10.3.0"}, "hides the real architecture"),
    ],
)
def test_conflicting_visibility_is_reported(workspace, env, expected):
    workspace.write("fake_bin/rocminfo", ROCMINFO).chmod(0o755)
    record = json.loads(workspace.run(f"{FOLDER}/diagnose.py", **env).stdout)
    assert record["architectures"] == ["gfx90a"]
    assert any(expected in problem for problem in record["problems"])


def test_scanner_reports_shared_code_and_skips_the_vendor_folder(workspace):
    workspace.write("kernels/cuda/fast.py", "import pynvml\n")
    workspace.write("src/device.py", "import torch\nx = torch.zeros(1, device='cuda')\n")
    assert workspace.run(f"{FOLDER}/scan_cuda.py").returncode == 0
    workspace.write("src/gpu.py", "import pynvml\nWARP_SIZE = 32\n")
    done = workspace.run(f"{FOLDER}/scan_cuda.py")
    assert [line.split(": ")[0] for line in done.stdout.splitlines()] == [
        "src/gpu.py:1",
        "src/gpu.py:2",
    ]


@pytest.mark.parametrize(("backend", "code"), [("FLASH_ATTENTION", 0), ("CUDNN_ATTENTION", 1)])
def test_unavailable_backend_fails_instead_of_falling_back(workspace, backend, code):
    options = ["--hypothesis", "H001", "--backend", backend, "--device", "cpu"]
    done = workspace.run(f"{FOLDER}/backend_check.py", *options)
    record = workspace.report("backend")
    assert done.returncode == code, done.stdout + done.stderr
    assert (record["backends"][backend] == "runs") is (code == 0)
