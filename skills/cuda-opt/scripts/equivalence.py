import argparse
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

import torch

from kit import project, report
from kit.case import Case, backward, load_case, move, pick_device
from kit.numerics import compare, tensors

COMPILED = "_orig_mod."


def snapshot(case: Case) -> dict[str, Any]:
    state = {k.replace(COMPILED, ""): v.cpu().clone() for k, v in case.model.state_dict().items()}
    output, loss = backward(case)
    grads = {
        name.replace(COMPILED, ""): p.grad.detach().double().cpu()
        for name, p in case.model.named_parameters()
        if p.grad is not None
    }
    results = tensors(output, "output") | tensors(loss, "loss")
    data = move((case.inputs, case.target), torch.device("cpu"))
    return {"state": state, "data": data, "outputs": results, "gradients": grads}


def adopt(case: Case, reference: dict[str, Any], device: torch.device) -> Case:
    names = {name.replace(COMPILED, ""): name for name in case.model.state_dict()}
    if names.keys() != reference["state"].keys():
        raise SystemExit("reference and candidate have different parameters")
    case.model.load_state_dict({names[k]: v for k, v in reference["state"].items()})
    inputs, target = move(reference["data"], device)
    return case._replace(inputs=inputs, target=target)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--reference", required=True, help="module:function, or a saved .pt file")
    parser.add_argument("--candidate", help="module:function")
    parser.add_argument("--save", help="write the reference to this .pt for another machine")
    parser.add_argument("--hypothesis")
    parser.add_argument("--reference-device", default="cuda")
    parser.add_argument("--device", default="cuda")
    parser.add_argument("--seed", type=int, default=0)
    args = parser.parse_args()
    if args.reference == args.candidate and args.reference_device == args.device:
        raise SystemExit("reference and candidate are the same: this check could never fail")

    if args.reference.endswith(".pt"):
        reference = torch.load(args.reference, weights_only=True)
    else:
        device = pick_device(args.reference_device)
        reference = snapshot(load_case(args.reference, args.seed, device))
    if args.save:
        torch.save(reference, args.save)
    if not args.candidate:
        return 0
    if not args.hypothesis:
        raise SystemExit("--hypothesis is required to record a comparison")

    device = pick_device(args.device)
    candidate = snapshot(adopt(load_case(args.candidate, args.seed, device), reference, device))
    limits = project.intent("tolerance")
    outputs = compare(reference["outputs"], candidate["outputs"])
    gradients = compare(reference["gradients"], candidate["gradients"])
    passed = (
        outputs["finite"]
        and gradients["finite"]
        and outputs["max_relative"] <= limits["output_relative"]
        and gradients["max_relative"] <= limits["gradient_relative"]
    )
    body = {
        "reference": args.reference,
        "candidate": args.candidate,
        "outputs": outputs,
        "gradients": gradients,
        "tolerance": limits,
    }
    return report.save(args.hypothesis, "equivalence", passed, body)


if __name__ == "__main__":
    raise SystemExit(main())
