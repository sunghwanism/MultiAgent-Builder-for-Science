import argparse
import json
import sys
import time
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

import torch
from torch.profiler import ProfilerActivity, profile

from kit import project
from kit.case import add_options, backward, load_case, pick_device


def peak_flops(device: torch.device) -> float:
    size = 4096 if device.type == "cuda" else 1024
    matrix = torch.randn(size, size, device=device)
    for _ in range(3):
        matrix @ matrix
    if device.type == "cuda":
        torch.cuda.synchronize()
    started = time.perf_counter()
    for _ in range(10):
        matrix @ matrix
    if device.type == "cuda":
        torch.cuda.synchronize()
    return 10 * 2 * size**3 / (time.perf_counter() - started)


def bound(launch_limited: bool, fraction: float | None) -> str:
    if launch_limited:
        return "launch: the GPU waits for Python and op dispatch"
    if fraction is None:
        return "unknown: no op reports FLOPs"
    if fraction >= 0.5:
        return "compute"
    return "memory or small kernels: far below matmul throughput"


def main() -> int:
    parser = argparse.ArgumentParser()
    add_options(parser)
    parser.add_argument("--label", required=True)
    parser.add_argument("--warmup", type=int, default=10)
    parser.add_argument("--steps", type=int, default=10)
    parser.add_argument("--top", type=int, default=10)
    args = parser.parse_args()

    device = pick_device(args.device)
    gpu = device.type == "cuda"
    peak = peak_flops(device)
    case = load_case(args.case, args.seed, device)
    for _ in range(args.warmup):
        backward(case)
    activities = [ProfilerActivity.CPU] + ([ProfilerActivity.CUDA] if gpu else [])
    with profile(activities=activities, with_flops=True) as trace:
        if gpu:
            torch.cuda.synchronize()
        started = time.perf_counter()
        for _ in range(args.steps):
            backward(case)
        if gpu:
            torch.cuda.synchronize()
        wall_us = (time.perf_counter() - started) * 1e6

    events = trace.key_averages()
    clock = "self_device_time_total" if gpu else "self_cpu_time_total"
    ranked = sorted(events, key=lambda event: getattr(event, clock), reverse=True)
    busy_us = sum(getattr(event, clock) for event in events)
    flops = sum(event.flops for event in events if event.flops)
    fraction = flops / (busy_us / 1e6) / peak if flops else None
    launch_limited = gpu and busy_us / wall_us < 0.5
    top: list[dict[str, Any]] = [
        {"op": e.key, "share": round(getattr(e, clock) / busy_us, 4), "calls": e.count}
        for e in ranked[: args.top]
    ]
    record = {
        "label": args.label,
        "device": torch.cuda.get_device_name() if gpu else "cpu",
        "step_ms": wall_us / args.steps / 1000,
        "device_busy_fraction": busy_us / wall_us if gpu else None,
        "flops_fraction_of_matmul_peak": fraction,
        "bound": bound(launch_limited, fraction),
        "top": top,
    }
    folder = project.path("runs") / "profile"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{args.label}.json").write_text(json.dumps(record, indent=2) + "\n")
    trace.export_chrome_trace(str(folder / f"{args.label}.trace.json"))
    print(json.dumps(record, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
