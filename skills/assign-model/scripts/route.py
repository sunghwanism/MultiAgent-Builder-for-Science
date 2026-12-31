import argparse
import json
import os
import sys
import tomllib
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from kit import project

JUDGMENT = ["routine", "scoped", "open", "frontier"]
RISK = ["low", "high"]
OVERRIDES = ["CLAUDE_CODE_EFFORT_LEVEL", "CLAUDE_CODE_SUBAGENT_MODEL_FORCE"]


def table() -> dict[str, Any]:
    return tomllib.loads((project.root() / "skills/assign-model/routing.toml").read_text())


def records() -> Path:
    return project.path("runs") / "routing.jsonl"


def announce(model: str, effort: str, routing: dict[str, Any]) -> int:
    print(f"model={model} effort={effort}")
    if {model, effort} & set(routing["ask_first"]):
        print("ask the human before using this")
    for name in OVERRIDES:
        if name in os.environ:
            print(f"{name}={os.environ[name]} is set and wins over this choice")
    return 0


def pick(args: argparse.Namespace) -> int:
    routing = table()
    return announce(*routing[args.judgment][args.risk], routing)


def step_up(ladder: list[str], current: str) -> str | None:
    position = ladder.index(current) + 1
    return ladder[position] if position < len(ladder) else None


def escalate(args: argparse.Namespace) -> int:
    routing = table()
    model, effort = args.model, args.effort
    stronger = step_up(routing["models"], model)
    deeper = step_up(routing["efforts"], effort)
    if args.problem == "shallow" and deeper:
        return announce(model, deeper, routing)
    if stronger:
        return announce(stronger, effort, routing)
    if deeper:
        return announce(model, deeper, routing)
    print("nothing stronger is left: split the task or ask the human")
    return 1


def log(args: argparse.Namespace) -> int:
    fields = ["agent", "judgment", "risk", "model", "effort", "outcome"]
    entry = {field: getattr(args, field) for field in fields}
    records().parent.mkdir(parents=True, exist_ok=True)
    with records().open("a") as handle:
        handle.write(json.dumps(entry) + "\n")
    return 0


def advice(passed: int, total: int, minimum: int) -> str:
    if total < minimum:
        return "too few records"
    if passed == total:
        return "always passes: try one step cheaper"
    if passed / total < 2 / 3:
        return "fails often: go one step up"
    return "keep"


def review(_: argparse.Namespace) -> int:
    routing = table()
    lines = records().read_text().splitlines() if records().exists() else []
    entries = [json.loads(line) for line in lines]
    for judgment in JUDGMENT:
        for risk in RISK:
            model, effort = routing[judgment][risk]
            cell = {"judgment": judgment, "risk": risk, "model": model, "effort": effort}
            seen = [entry for entry in entries if cell.items() <= entry.items()]
            passed = sum(entry["outcome"] == "pass" for entry in seen)
            verdict = advice(passed, len(seen), routing["minimum_records"])
            print(f"{judgment}/{risk} {model} {effort}: {passed}/{len(seen)} passed, {verdict}")
    return 0


def main() -> int:
    routing = table()
    parser = argparse.ArgumentParser()
    menu = parser.add_subparsers(required=True)
    commands = {name: menu.add_parser(name) for name in ["pick", "escalate", "log", "review"]}
    for name, action in zip(commands, [pick, escalate, log, review], strict=True):
        commands[name].set_defaults(action=action)
    for name in ["pick", "log"]:
        commands[name].add_argument("--judgment", choices=JUDGMENT, required=True)
        commands[name].add_argument("--risk", choices=RISK, required=True)
    for name in ["escalate", "log"]:
        commands[name].add_argument("--model", choices=routing["models"], required=True)
        commands[name].add_argument("--effort", choices=routing["efforts"], required=True)
    commands["escalate"].add_argument("--problem", choices=["shallow", "wrong"], required=True)
    commands["log"].add_argument("--agent", required=True)
    commands["log"].add_argument("--outcome", choices=["pass", "fail"], required=True)
    args = parser.parse_args()
    return args.action(args)


if __name__ == "__main__":
    raise SystemExit(main())
