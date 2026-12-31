import argparse
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

import torch

from kit import project, report
from kit.case import Case, add_options, backward, load_case, pick_device


def training_optimizer(case: Case, fallback_rate: float) -> torch.optim.Optimizer:
    parameters = list(case.model.parameters())
    supplied = case.optimizer
    if supplied is None:
        return torch.optim.Adam(parameters, lr=fallback_rate)
    if isinstance(supplied, torch.optim.Optimizer):
        optimizer = supplied
    else:
        optimizer = supplied(iter(parameters))
    if not isinstance(optimizer, torch.optim.Optimizer):
        raise SystemExit("the adapter optimizer factory must return a torch.optim.Optimizer")
    model_parameters = {id(parameter) for parameter in parameters}
    if any(
        id(p) not in model_parameters for group in optimizer.param_groups for p in group["params"]
    ):
        raise SystemExit(
            "optimizer parameters differ from the loaded model; pass an optimizer factory"
        )
    return optimizer


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--hypothesis", required=True)
    add_options(parser)
    args = parser.parse_args()
    rules = project.setting("preflight")
    device = pick_device(args.device)

    first, second = (float(backward(load_case(args.case, args.seed, device))[1]) for _ in range(2))
    case = load_case(args.case, args.seed, device)
    case.model.train()
    backward(case)
    silent = [
        name
        for name, p in case.model.named_parameters()
        if p.requires_grad and (p.grad is None or not p.grad.any())
    ]
    broken = [
        name
        for name, p in case.model.named_parameters()
        if p.grad is not None and not torch.isfinite(p.grad).all()
    ]

    optimizer = training_optimizer(case, rules["learning_rate"])
    optimizer_info = {
        "name": type(optimizer).__name__,
        "learning_rates": [float(group["lr"]) for group in optimizer.param_groups],
        "source": "fallback (not the project's optimizer)" if case.optimizer is None else "adapter",
    }
    losses: list[float] = []
    for _ in range(rules["steps"]):
        losses.append(float(backward(case)[1]))
        if not math.isfinite(losses[-1]):
            break
        optimizer.step()
    checks = {
        "repeatable": first == second,
        "gradient_reaches_every_parameter": not silent,
        "gradient_finite": not broken,
        "overfits_one_batch": losses[-1] <= rules["target_loss_ratio"] * losses[0],
    }
    body = {
        "checks": checks,
        "optimizer": optimizer_info,
        "loss_first": losses[0],
        "loss_last": losses[-1],
        "steps": len(losses),
        "parameters_without_gradient": silent,
        "parameters_with_bad_gradient": broken,
    }
    return report.save(args.hypothesis, "preflight", all(checks.values()), body)


if __name__ == "__main__":
    raise SystemExit(main())
