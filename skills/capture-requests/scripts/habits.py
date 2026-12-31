import argparse
import json
import re
import sys
from collections import defaultdict
from collections.abc import Iterator
from datetime import date
from itertools import groupby
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from kit import project
from kit.transcripts import COMMAND, entries, human_texts, mask, newest_first, tool_calls

HEREDOC = re.compile(r"<<-?\s*['\"]?(\w+)['\"]?.*?^\1$", re.DOTALL | re.MULTILINE)
SPLIT = re.compile(r"&&|\|\||[;|&\n]")
WRAPPER = re.compile(
    r"^(?:\w+=\S+\s+)*(?:uv run\s+(?:-\S+\s+)*)?(?:python[\d.]*\s+(?=[\w./-]+\.py))?"
)
BLOCK = re.compile(r"^(?:(?:do|then|else|if|elif|while|until|time)\s+)+")
SYNTAX = {"for", "do", "done", "if", "then", "else", "elif", "fi", "while", "until", "case", "esac"}
WORD = re.compile(r"^[A-Za-z][\w-]*$")
PROGRAM = re.compile(r"^[A-Za-z][\w./-]*$")
OPENED = re.compile(r"<ide_opened_file>The user opened the file (.+?) in the IDE")
SEEN = re.compile(r"[0-9a-f]{8}(#\d+)?")
CHANGES = ["skill", "declined", "observed"]

Sightings = dict[str, list[str]]


def folder() -> Path:
    return project.path("custom")


def commands(script: str) -> Iterator[str]:
    ignored = project.setting("custom.ignore_commands")
    for part in SPLIT.split(HEREDOC.sub("", script)):
        words = WRAPPER.sub("", BLOCK.sub("", part.strip())).split()
        if not words or not PROGRAM.match(words[0]) or words[0] in {*ignored, *SYNTAX}:
            continue
        has_action = len(words) > 1 and WORD.match(words[1])
        yield f"{words[0]} {words[1]}" if has_action else words[0]


def collect() -> dict[str, Sightings]:
    found: dict[str, Sightings] = {
        name: defaultdict(list)
        for name in ["commands", "sequences", "files opened", "slash commands"]
    }
    seen: set[str] = set()
    for file in newest_first():
        session = file.stem[:8]
        ran: list[str] = []
        for entry in entries(file, seen):
            for tool, given in tool_calls(entry):
                if tool == "Bash":
                    ran += commands(given.get("command", ""))
            for text in human_texts(entry):
                for path in OPENED.findall(text):
                    found["files opened"][path.removeprefix(f"{project.target()}/")].append(session)
                for name in COMMAND.findall(text):
                    found["slash commands"][f"/{name}"].append(session)
        for name in ran:
            found["commands"][name].append(session)
        steps = [name for name, _ in groupby(ran)]
        for first, second, third in zip(steps, steps[1:], steps[2:], strict=False):
            found["sequences"][f"{first} -> {second} -> {third}"].append(session)
    return found


def find(args: argparse.Namespace) -> int:
    least = project.setting("custom.minimum_sightings")
    for kind, sightings in collect().items():
        often = [(name, seen) for name, seen in sightings.items() if len(seen) >= least]
        often.sort(key=lambda item: (len(set(item[1])), len(item[1])), reverse=True)
        print(f"{kind.upper()}")
        for name, seen in often[: args.top]:
            sessions = " ".join(sorted(set(seen)))
            print(f"  {len(seen)} times in {len(set(seen))} sessions: {mask(name)} [{sessions}]")
        if not often:
            print("  nothing repeated enough")
    return 0


def read(path: Path) -> dict[str, Any]:
    head = path.read_text().split("---\n", 2)[1]
    return {k: json.loads(v) for k, v in (line.split(": ", 1) for line in head.splitlines())}


def habits() -> list[dict[str, Any]]:
    return [read(path) for path in sorted(folder().glob("*.md")) if path.name != "INDEX.md"]


def write(habit: dict[str, Any]) -> None:
    folder().mkdir(parents=True, exist_ok=True)
    head = [f"{key}: {json.dumps(value, ensure_ascii=False)}" for key, value in habit.items()]
    seen = habit["seen"]
    body = [f"# {habit['name']}", "", "## What happens", "", habit["what"], ""]
    body += ["## As a skill it would", "", habit["skill"], ""]
    body += ["## Seen", "", f"{len(seen)} times: {', '.join(seen)}"]
    text = "\n".join(["---", *head, "---", *body])
    (folder() / f"{habit['name']}.md").write_text(text + "\n")
    rows = [
        "# Habits",
        "",
        "| habit | status | seen | last | what happens |",
        "|---|---|---|---|---|",
    ]
    for item in habits():
        cells = [f"[{item['name']}]({item['name']}.md)", item["status"], str(len(item["seen"]))]
        cells += [item["last"], item["what"].replace("|", "/")]
        rows.append("| " + " | ".join(cells) + " |")
    (folder() / "INDEX.md").write_text("\n".join(rows) + "\n")


def note(args: argparse.Namespace) -> int:
    if not re.fullmatch(r"[a-z][a-z0-9-]*", args.name) or args.name == "index":
        raise SystemExit("name looks like check-before-commit")
    wrong = [item for item in args.seen if not SEEN.fullmatch(item)]
    if wrong:
        raise SystemExit(f"--seen takes session#turn, not {', '.join(wrong)}")
    path = folder() / f"{args.name}.md"
    today = date.today().isoformat()
    old = read(path) if path.exists() else {"status": "observed", "first": today, "seen": []}
    write(
        {
            "name": args.name,
            "status": old["status"],
            "first": old["first"],
            "last": today,
            "seen": sorted({*old["seen"], *args.seen}),
            "what": " ".join(mask(args.what).split()),
            "skill": " ".join(mask(args.skill).split()),
        }
    )
    print(path.relative_to(project.root()))
    return 0


def due(_: argparse.Namespace) -> int:
    rules = project.setting("custom")
    for habit in habits():
        sessions = {item.partition("#")[0] for item in habit["seen"]}
        ready = (
            habit["status"] == "observed"
            and len(habit["seen"]) >= rules["minimum_sightings"]
            and len(sessions) >= rules["minimum_sessions"]
        )
        if ready:
            print(f"{habit['name']}: {len(habit['seen'])} times in {len(sessions)} sessions")
            print(f"  what happens: {habit['what']}\n  as a skill: {habit['skill']}")
    return 0


def mark(args: argparse.Namespace) -> int:
    path = folder() / f"{args.name}.md"
    if not path.is_file():
        raise SystemExit(f"no habit named {args.name}")
    write(read(path) | {"status": args.status})
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    menu = parser.add_subparsers(required=True)
    command = menu.add_parser("find")
    command.set_defaults(action=find)
    command.add_argument("--top", type=int, default=12)
    command = menu.add_parser("note")
    command.set_defaults(action=note)
    command.add_argument("name")
    command.add_argument("--what", required=True)
    command.add_argument("--skill", required=True)
    command.add_argument("--seen", nargs="+", required=True)
    menu.add_parser("due").set_defaults(action=due)
    command = menu.add_parser("mark")
    command.set_defaults(action=mark)
    command.add_argument("name")
    command.add_argument("--status", choices=CHANGES, required=True)
    args = parser.parse_args()
    return args.action(args)


if __name__ == "__main__":
    raise SystemExit(main())
