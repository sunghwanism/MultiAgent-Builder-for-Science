import argparse
import os
import shutil
import sys
from collections.abc import Callable, Iterable
from importlib import import_module
from typing import Any, NamedTuple

import torch
from torch import Tensor, nn
from torch.optim import Optimizer

from kit import project


class Case(NamedTuple):
    model: nn.Module
    inputs: tuple[Any, ...]
    target: Any
    loss: Callable[[Any, Any], Tensor]
    optimizer: Optimizer | Callable[[Iterable[nn.Parameter]], Optimizer] | None = None


def refuse_login_node() -> None:
    if shutil.which("sbatch") and "SLURM_JOB_ID" not in os.environ:
        raise SystemExit("this is a login node: run it inside a job (skill: slurm-ops)")


def add_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--case")
    parser.add_argument("--device", default="cuda")
    parser.add_argument("--seed", type=int, default=0)


def pick_device(name: str) -> torch.device:
    if name == "cuda" and not torch.cuda.is_available():
        raise SystemExit("no GPU visible to PyTorch; pass --device cpu if that is intended")
    return torch.device(name)


def move(value: Any, device: torch.device) -> Any:
    if isinstance(value, Tensor):
        return value.to(device)
    if isinstance(value, (list, tuple)):
        return tuple(move(item, device) for item in value)
    if isinstance(value, dict):
        return {key: move(item, device) for key, item in value.items()}
    return value


def load_case(spec: str | None, seed: int, device: torch.device) -> Case:
    refuse_login_node()
    module, _, function = (spec or project.setting("adapters.case")).partition(":")
    sys.path.insert(0, str(project.target()))
    torch.manual_seed(seed)
    case = getattr(import_module(module), function)()
    if not isinstance(case, Case):
        raise SystemExit(f"{module}:{function} must return kit.case.Case")
    return case._replace(
        model=case.model.to(device),
        inputs=move(case.inputs, device),
        target=move(case.target, device),
    )


def backward(case: Case) -> tuple[Any, Tensor]:
    case.model.zero_grad(set_to_none=True)
    output = case.model(*case.inputs)
    loss = case.loss(output, case.target)
    if loss.ndim != 0:
        raise SystemExit(f"loss must be a scalar, got shape {tuple(loss.shape)}")
    loss.backward()
    return output, loss.detach()


def grad_norm(model: nn.Module) -> float:
    grads = [p.grad.detach().double().norm() for p in model.parameters() if p.grad is not None]
    if not grads:
        raise SystemExit("no parameter received a gradient")
    return float(torch.stack(grads).norm())
