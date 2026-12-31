import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from kit import project

LINE = "- [{mark}] Q{number:03} | {lane} | {source} | {text}"


def entries() -> list[list[str]]:
    file = project.path("queue")
    lines = file.read_text().splitlines() if file.exists() else []
    return [line[2:].split(" | ", 3) for line in lines if line.startswith("- [")]


def add(args: argparse.Namespace) -> int:
    known = entries()
    text = " ".join(args.text.split())
    if any(entry[3] == text for entry in known):
        print("already queued")
        return 0
    file = project.path("queue")
    if not file.exists():
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text("# Queue\n\n")
    line = LINE.format(
        mark=" ", number=len(known) + 1, lane=args.lane, source=args.source, text=text
    )
    with file.open("a") as handle:
        handle.write(line + "\n")
    print(line)
    return 0


def show(args: argparse.Namespace) -> int:
    for state, lane, source, text in entries():
        if state.startswith("[ ]") and lane == args.lane:
            print(f"{state[4:]} [{source}] {text}")
    return 0


def resolve(args: argparse.Namespace) -> int:
    file = project.path("queue")
    lines = file.read_text().splitlines()
    for key in args.ids:
        matches = [n for n, line in enumerate(lines) if line.startswith(f"- [ ] {key} |")]
        if not matches:
            raise SystemExit(f"{key} is not open")
        done = lines[matches[0]].replace("- [ ]", "- [x]", 1)
        lines[matches[0]] = f"{done} -> {args.by}"
    file.write_text("\n".join(lines) + "\n")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    menu = parser.add_subparsers(required=True)
    command = menu.add_parser("add")
    command.set_defaults(action=add)
    command.add_argument("text")
    command.add_argument("--source", required=True)
    command.add_argument("--lane", choices=["now", "garden"], required=True)
    command = menu.add_parser("list")
    command.set_defaults(action=show)
    command.add_argument("--lane", choices=["now", "garden"], default="now")
    command = menu.add_parser("resolve")
    command.set_defaults(action=resolve)
    command.add_argument("ids", nargs="+")
    command.add_argument("--by", required=True)
    args = parser.parse_args()
    return args.action(args)


if __name__ == "__main__":
    raise SystemExit(main())
