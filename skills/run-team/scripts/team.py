import argparse
import json
import os
import subprocess
import sys
import tomllib
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from kit import project

START_MS = 60000


def members() -> dict[str, dict[str, Any]]:
    return tomllib.loads((project.root() / "team.toml").read_text())["agents"]


def herdr(*args: str) -> str:
    if os.environ.get("HERDR_ENV") != "1":
        raise SystemExit("not inside herdr: open the project with `herdr` first")
    done = subprocess.run(["herdr", *args], capture_output=True, text=True)
    if done.returncode:
        raise SystemExit(f"herdr {' '.join(args[:2])}: {(done.stderr or done.stdout).strip()}")
    return done.stdout


def model_options(member: dict[str, Any]) -> list[str]:
    options = ["--model", member["model"]]
    if "effort" not in member:
        return options
    if member["kind"] == "codex":
        return [*options, "-c", f"model_reasoning_effort={member['effort']}"]
    return [*options, "--effort", member["effort"]]


def direction() -> str:
    layout = json.loads(herdr("pane", "layout", "--pane", os.environ["HERDR_PANE_ID"]))
    panes = layout["result"]["layout"]["panes"]
    mine = next(pane for pane in panes if pane["pane_id"] == os.environ["HERDR_PANE_ID"])
    return "right" if mine["rect"]["width"] > 160 else "down"


def start(args: argparse.Namespace) -> int:
    member = members()[args.name]
    name = args.name
    if args.fallback:
        if "fallback" not in member:
            raise SystemExit(f"{name} has no fallback in team.toml")
        member, name = member["fallback"], f"{name}-fallback"
    place = ["--cwd", str(project.target()), "--no-focus"]
    split = herdr("pane", "split", "--current", "--direction", direction(), *place)
    pane = json.loads(split)["result"]["pane"]["pane_id"]
    herdr("pane", "wait-output", pane, "--regex", r"\S", "--timeout", "10000")
    where = ["--kind", member["kind"], "--pane", pane, "--timeout", str(START_MS)]
    herdr("agent", "start", name, *where, "--", *model_options(member))
    print(f"{name}: {member['kind']} {member['model']} in {pane}")
    return 0


def send(args: argparse.Namespace) -> int:
    task = args.task.resolve()
    if not task.is_file():
        raise SystemExit(f"no task file at {task}")
    words = f"Read {task} and do that task. Your lead wrote it for you."
    wait = ["--wait", "--timeout", str(args.minutes * 60000)]
    answer = json.loads(herdr("agent", "prompt", args.name, words, *wait))
    print(json.dumps(answer["result"], indent=2))
    return 0


def read(args: argparse.Namespace) -> int:
    source = ["--source", "recent-unwrapped", "--lines", str(args.lines)]
    print(herdr("agent", "read", args.name, *source))
    return 0


def status(_: argparse.Namespace) -> int:
    live = {a.get("name"): a for a in json.loads(herdr("agent", "list"))["result"]["agents"]}
    for name, member in members().items():
        for title in (name, f"{name}-fallback"):
            if title in live:
                print(f"{title}: {live[title]['agent_status']} in {live[title]['pane_id']}")
        if name not in live:
            print(f"{name}: not running, {member['job']}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    menu = parser.add_subparsers(required=True)
    command = menu.add_parser("start")
    command.set_defaults(action=start)
    command.add_argument("name", choices=members())
    command.add_argument("--fallback", action="store_true")
    command = menu.add_parser("send")
    command.set_defaults(action=send)
    command.add_argument("name")
    command.add_argument("task", type=Path)
    command.add_argument("--minutes", type=int, default=20)
    command = menu.add_parser("read")
    command.set_defaults(action=read)
    command.add_argument("name")
    command.add_argument("--lines", type=int, default=120)
    menu.add_parser("status").set_defaults(action=status)
    args = parser.parse_args()
    return args.action(args)


if __name__ == "__main__":
    raise SystemExit(main())
