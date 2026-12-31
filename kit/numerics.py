from typing import Any

import torch
from torch import Tensor


def tensors(value: Any, name: str) -> dict[str, Tensor]:
    if isinstance(value, Tensor):
        return {name: value.detach().double().cpu()}
    if isinstance(value, dict):
        items = value.items()
    elif isinstance(value, (list, tuple)):
        items = enumerate(value)
    else:
        return {}
    return {key: t for index, item in items for key, t in tensors(item, f"{name}.{index}").items()}


def compare(reference: dict[str, Tensor], candidate: dict[str, Tensor]) -> dict[str, Any]:
    if not reference or reference.keys() != candidate.keys():
        raise SystemExit(f"tensors differ: {sorted(reference.keys() ^ candidate.keys())}")
    worst = {"name": "", "max_absolute": 0.0, "max_relative": 0.0}
    finite = True
    for name, expected in reference.items():
        actual = candidate[name]
        if expected.shape != actual.shape:
            raise SystemExit(f"{name}: shape {tuple(expected.shape)} vs {tuple(actual.shape)}")
        finite = finite and bool(torch.isfinite(actual).all() and torch.isfinite(expected).all())
        if expected.numel() == 0:
            continue
        absolute = float((expected - actual).abs().max())
        scale = float(expected.abs().max())
        relative = absolute / scale if scale > 0 else (0.0 if absolute == 0 else float("inf"))
        if relative >= worst["max_relative"]:
            worst = {"name": name, "max_absolute": absolute, "max_relative": relative}
    return {"finite": finite, **worst}
