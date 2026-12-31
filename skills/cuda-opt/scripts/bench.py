import argparse
import json
import math
import sys
import time
from pathlib import Path
from statistics import median, quantiles

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

import torch

from kit import project
from kit.case import Case, add_options, backward, grad_norm, load_case, pick_device


def step(case: Case, mode: str) -> float:
    if mode == "train":
        return float(backward(case)[1])
    with torch.inference_mode():
        return float(case.loss(case.model(*case.inputs), case.target))


def forward_only(case: Case, mode: str) -> None:
    if mode == "train":
        backward(case)
    else:
        with torch.inference_mode():
            case.model(*case.inputs)


def timed(case: Case, mode: str, steps: int, gpu: bool) -> tuple[list[float], list[float]]:
    wall_ms: list[float] = []
    device_ms: list[float] = []
    for _ in range(steps):
        if not gpu:
            started = time.perf_counter()
            forward_only(case, mode)
            wall_ms.append((time.perf_counter() - started) * 1000)
            continue
        begin, end = (torch.cuda.Event(enable_timing=True) for _ in range(2))
        torch.cuda.synchronize()
        started = time.perf_counter()
        begin.record()
        forward_only(case, mode)
        end.record()
        torch.cuda.synchronize()
        wall_ms.append((time.perf_counter() - started) * 1000)
        device_ms.append(begin.elapsed_time(end))
    return wall_ms, device_ms


def summary(values: list[float]) -> dict[str, float] | None:
    if not values:
        return None
    return {"median": median(values), "p95": quantiles(values, n=20)[-1]}


def main() -> int:
    parser = argparse.ArgumentParser()
    add_options(parser)
    parser.add_argument("--label", required=True)
    parser.add_argument("--mode", choices=["infer", "train"], required=True)
    parser.add_argument("--items-per-step", type=int, required=True)
    parser.add_argument("--warmup", type=int, default=20)
    parser.add_argument("--steps", type=int, default=100)
    args = parser.parse_args()
    if args.warmup < 1 or args.steps < 20:
        raise SystemExit("needs at least 1 warmup step and 20 timed steps")

    device = pick_device(args.device)
    gpu = device.type == "cuda"
    case = load_case(args.case, args.seed, device)
    for _ in range(args.warmup):
        forward_only(case, args.mode)
    if gpu:
        torch.cuda.reset_peak_memory_stats()
    wall_ms, device_ms = timed(case, args.mode, args.steps, gpu)
    peak = torch.cuda.max_memory_allocated() / 1e9 if gpu else None
    loss = step(case, args.mode)
    norm = grad_norm(case.model) if args.mode == "train" else 0.0
    record = {
        "label": args.label,
        "settings": {
            "mode": args.mode,
            "device": torch.cuda.get_device_name() if gpu else "cpu",
            "torch": torch.__version__,
            "seed": args.seed,
            "warmup": args.warmup,
            "steps": args.steps,
            "items_per_step": args.items_per_step,
        },
        "wall_ms": summary(wall_ms),
        "device_ms": summary(device_ms),
        "items_per_second": args.items_per_step / (median(wall_ms) / 1000),
        "peak_memory_gb": peak,
        "loss": loss,
        "grad_norm": norm,
        "finite": math.isfinite(loss) and math.isfinite(norm),
    }
    target = project.path("runs") / "bench" / f"{args.label}.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(record, indent=2) + "\n")
    print(json.dumps(record, indent=2))
    return 0 if record["finite"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
