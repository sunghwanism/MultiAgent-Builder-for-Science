import argparse
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from kit import project
from kit.transcripts import Entry, Session, entries, human_texts, mask, newest_first, texts

MACHINE = re.compile(r"<(system-reminder|local-command|command-|task-notification|ide_)")
SOURCE = re.compile(r"^- ([\w-]+): turns? ([\d,\u2013 -]+)$")


def spoken(entry: Entry) -> tuple[str, str] | None:
    if entry.get("isSidechain"):
        return None
    role, blocks = "human", human_texts(entry)
    if entry.get("type") == "assistant" and not entry.get("isMeta"):
        role, blocks = "agent", texts(entry["message"]["content"])
    text = mask("\n".join(b for b in blocks if not MACHINE.match(b.strip())).strip())
    return (role, text) if text else None


def turns(file: Session | Path) -> list[tuple[str, str]]:
    found: list[tuple[str, str]] = []
    for entry in entries(file, set()):
        turn = spoken(entry)
        if turn is None or turn[1].startswith("[Request interrupted") or turn in found[-3:]:
            continue
        found.append(turn)
    return found


def chosen(ranges: str) -> set[int]:
    numbers: set[int] = set()
    for part in ranges.replace("\u2013", "-").split(","):
        first, _, last = part.strip().partition("-")
        numbers.update(range(int(first), int(last or first) + 1))
    return numbers


def resolve(session: str) -> Session:
    files = [f for f in newest_first() if session == "latest" or f.stem.startswith(session)]
    if not files:
        raise SystemExit(f"no transcript for {session!r}")
    if session != "latest" and len(files) > 1:
        raise SystemExit(f"ambiguous session {session!r}; use a longer ID")
    return files[0]


def saved_turns() -> dict[str, set[int]]:
    saved: dict[str, set[int]] = {}
    for file in sorted(project.path("themes").glob("*.md")):
        _, _, sources = file.read_text().partition("\n## Sources\n")
        for line in sources.splitlines():
            if line.startswith("#"):
                break
            match = SOURCE.fullmatch(line.strip())
            if match:
                saved.setdefault(match[1], set()).update(chosen(match[2]))
    return saved


def outline(args: argparse.Namespace) -> int:
    files = [resolve(args.session)] if args.session else newest_first()
    saved = saved_turns()
    print(f"Themes directory: {project.path('themes').resolve()}")
    pending = False
    for file in files:
        completed = set().union(*(nums for key, nums in saved.items() if file.stem.startswith(key)))
        remaining = [(n, turn) for n, turn in enumerate(turns(file), 1) if n not in completed]
        if remaining:
            pending = True
            if file.stem != files[0].stem:
                numbers = f"{remaining[0][0]}-{remaining[-1][0]}"
                print(f"session {file.stem[:8]}: {len(remaining)} unsaved turns in {numbers}")
                continue
            print(f"session {file.stem[:8]}")
            for number, (role, text) in remaining:
                print(f"{number} {role}: {' '.join(text.split())[: args.width]}")
    if not pending:
        print("No unsaved turns in available transcripts.")
    return 0


def pick(args: argparse.Namespace) -> int:
    wanted = chosen(args.turns)
    for number, (role, text) in enumerate(turns(resolve(args.session)), start=1):
        if number in wanted:
            print(f"## {number} {role}\n{text}\n")
    return 0


def requests(args: argparse.Namespace) -> int:
    for file in newest_first()[: args.sessions]:
        for number, (role, text) in enumerate(turns(file), start=1):
            if role == "human":
                print(f"{file.stem[:8]}#{number}: {' '.join(text.split())[: args.width]}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    menu = parser.add_subparsers(required=True)
    command = menu.add_parser("outline")
    command.set_defaults(action=outline)
    command.add_argument("--session")
    command.add_argument("--width", type=int, default=240)
    command = menu.add_parser("pick")
    command.set_defaults(action=pick)
    command.add_argument("--session", default="latest")
    command.add_argument("--turns", required=True)
    command = menu.add_parser("requests")
    command.set_defaults(action=requests)
    command.add_argument("--sessions", type=int, default=10)
    command.add_argument("--width", type=int, default=400)
    args = parser.parse_args()
    return args.action(args)


if __name__ == "__main__":
    raise SystemExit(main())
