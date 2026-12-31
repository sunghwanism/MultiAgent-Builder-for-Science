import argparse
import json
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from kit import project
from kit.transcripts import mask, newest_first


def ledger() -> Path:
    return project.path("changes") / "ledger.jsonl"


def records() -> dict[str, dict[str, Any]]:
    found: dict[str, dict[str, Any]] = {}
    lines = ledger().read_text().splitlines() if ledger().is_file() else []
    for line in lines:
        event = json.loads(line)
        found[event["name"]] = found.get(event["name"], {}) | event
    return found


def append(event: dict[str, Any]) -> None:
    ledger().parent.mkdir(parents=True, exist_ok=True)
    with ledger().open("a") as file:
        file.write(json.dumps(event, ensure_ascii=False) + "\n")


def now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def begin(args: argparse.Namespace) -> int:
    if args.name in records():
        raise SystemExit(f"{args.name} is already in the ledger")
    commit = project.git("rev-parse", "--short", "HEAD")[0]
    told = {"why": mask(args.why), "expect": mask(args.expect)}
    append({"name": args.name, "part": args.part, **told, "before": commit, "opened": now()})
    return 0


def close(args: argparse.Namespace) -> int:
    known = records()
    if args.name not in known or "verdict" in known[args.name]:
        raise SystemExit(f"no open change named {args.name}")
    told = {"verdict": args.verdict, "result": mask(args.result)}
    append({"name": args.name, **told, "closed": now()})
    return 0


def due(_: argparse.Namespace) -> int:
    needed = project.setting("usage.minimum_sessions")
    times = [file.stat().st_mtime for file in newest_first()]
    for name, change in records().items():
        if "verdict" in change:
            continue
        opened = datetime.fromisoformat(change["opened"]).timestamp()
        since = sum(time > opened for time in times)
        state = "judge now" if since >= needed else f"wait, {since}/{needed} sessions"
        print(f"{name} ({change['part']}, before: {change['before']}): {state}")
        print(f"  why: {change['why']}\n  expected: {change['expect']}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    menu = parser.add_subparsers(required=True)
    command = menu.add_parser("open")
    command.set_defaults(action=begin)
    command.add_argument("name")
    for option in ("--part", "--why", "--expect"):
        command.add_argument(option, required=True)
    command = menu.add_parser("close")
    command.set_defaults(action=close)
    command.add_argument("name")
    command.add_argument("--verdict", choices=["kept", "reverted"], required=True)
    command.add_argument("--result", required=True)
    menu.add_parser("due").set_defaults(action=due)
    args = parser.parse_args()
    return args.action(args)


if __name__ == "__main__":
    raise SystemExit(main())
