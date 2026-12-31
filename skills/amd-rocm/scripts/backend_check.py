import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

import torch
from torch.nn.attention import SDPBackend, sdpa_kernel
from torch.profiler import ProfilerActivity, profile

from kit import project, report
from kit.case import Case, add_options, backward, load_case, pick_device
from kit.numerics import compare, tensors

BACKENDS = ["FLASH_ATTENTION", "EFFICIENT_ATTENTION", "MATH", "CUDNN_ATTENTION"]


def attention_ops(case: Case, backend: SDPBackend) -> tuple[dict, list[str]]:
    with sdpa_kernel([backend]), profile(activities=[ProfilerActivity.CPU]) as trace:
        output, _ = backward(case)
    names = {e.key for e in trace.key_averages() if "scaled_dot_product" in e.key}
    chosen = sorted(name for name in names if "Backward" not in name and "backward" not in name)
    return tensors(output, "output"), chosen


def usable(args: argparse.Namespace, device: torch.device) -> dict[str, str]:
    status: dict[str, str] = {}
    for name in BACKENDS:
        case = load_case(args.case, args.seed, device)
        try:
            attention_ops(case, getattr(SDPBackend, name))
            status[name] = "runs"
        except RuntimeError as error:
            status[name] = str(error).splitlines()[0][:160]
    return status


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--hypothesis", required=True)
    parser.add_argument("--backend", choices=BACKENDS, required=True)
    add_options(parser)
    args = parser.parse_args()
    device = pick_device(args.device)
    status = usable(args, device)
    body = {"requested": args.backend, "backends": status, "hip": torch.version.hip}
    if status[args.backend] != "runs":
        return report.save(args.hypothesis, "backend", False, body)

    actual, ops = attention_ops(
        load_case(args.case, args.seed, device), getattr(SDPBackend, args.backend)
    )
    expected, _ = attention_ops(load_case(args.case, args.seed, device), SDPBackend.MATH)
    if not ops:
        raise SystemExit("the case never calls scaled_dot_product_attention")
    difference = compare(expected, actual)
    limit = project.intent("tolerance.output_relative")
    passed = difference["finite"] and difference["max_relative"] <= limit
    body |= {"ops": ops, "difference_from_math": difference, "tolerance": limit}
    return report.save(args.hypothesis, "backend", passed, body)


if __name__ == "__main__":
    raise SystemExit(main())
