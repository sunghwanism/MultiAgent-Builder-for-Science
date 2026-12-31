import argparse
import re
import shutil
import sys
import tomllib
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from kit import project

HOME = "skills/tailor-template"
READABLE = {".md", ".py", ".toml", ".js", ".json", ".yml"}
RULE_PARTS = ("evaluation", "kernels")
RECORDS = ("docs/hypotheses/", "docs/themes/", "docs/specs/", "docs/custom/", f"{HOME}/")

Parts = dict[str, dict[str, Any]]


def load() -> Parts:
    return tomllib.loads((project.root() / HOME / "parts.toml").read_text())


def with_needs(parts: Parts, chosen: list[str]) -> dict[str, str]:
    unknown = [name for name in chosen if name not in parts]
    if unknown:
        raise SystemExit(f"unknown parts: {', '.join(unknown)}; see `tailor.py list`")
    kept = dict.fromkeys(chosen, "chosen")
    waiting = list(chosen)
    while waiting:
        name = waiting.pop()
        for need in parts[name].get("needs", []):
            if need not in kept:
                kept[need] = f"needed by {name}"
                waiting.append(need)
    return kept


def selection(parts: Parts, args: argparse.Namespace) -> dict[str, str]:
    if args.keep:
        return with_needs(parts, args.keep)
    with_needs(parts, args.drop)
    present = [name for name in parts if (project.root() / parts[name]["paths"][0]).exists()]
    kept = with_needs(parts, [name for name in present if name not in args.drop])
    held = [f"{name} is {kept[name]}" for name in args.drop if name in kept]
    if held:
        raise SystemExit(f"{'; '.join(held)}: drop both or neither")
    return kept


def exclusive(parts: Parts, kept: dict[str, str], field: str) -> list[str]:
    used = {item for name in kept for item in parts[name].get(field, [])}
    dropped = {item for name in parts.keys() - kept for item in parts[name].get(field, [])}
    return sorted(dropped - used)


def without_config(text: str, target: str) -> str:
    table, _, key = target.partition(".")
    kept: list[str] = []
    inside = False
    for line in text.splitlines():
        if line.startswith("["):
            inside = line == f"[{table}]"
        drop = inside and (not key or line.startswith(f"{key} = "))
        if not drop:
            kept.append(line)
    return "\n".join(kept).rstrip() + "\n"


def remove(root: Path, parts: Parts, kept: dict[str, str]) -> None:
    for name in exclusive(parts, kept, "paths"):
        path = root / name
        if path.is_dir():
            shutil.rmtree(path)
        elif path.exists():
            path.unlink()
    for item in exclusive(parts, kept, "config"):
        file, _, target = item.partition("#")
        path = root / file
        path.write_text(without_config(path.read_text(), target))


def mentions(root: Path, parts: Parts) -> list[str]:
    gone = [name for name, part in parts.items() if not (root / part["paths"][0]).exists()]
    words = [w for n in gone for w in ([] if n in RULE_PARTS else [n]) + parts[n].get("names", [])]
    if not words:
        return []
    pattern = re.compile(rf"(?<![\w-])({'|'.join(map(re.escape, words))})(?![\w-])")
    found: list[str] = []
    for name in project.files(root):
        file = root / name
        if file.suffix not in READABLE or not file.is_file() or name.startswith(RECORDS):
            continue
        for number, line in enumerate(file.read_text().splitlines(), start=1):
            if match := pattern.search(line):
                found.append(f"{name}:{number}: {match[1]}: {line.strip()[:120]}")
    return found


def require_recoverable(paths: list[str]) -> None:
    touched = project.git("status", "--porcelain", "--untracked-files=all", "--", *paths)
    if touched:
        raise SystemExit(
            "commit these first so that nothing is lost, or use --to for a separate copy:\n"
            + "\n".join(touched[:20])
        )


def copy_to(target: Path) -> Path:
    root = project.root()
    if target.is_relative_to(root):
        raise SystemExit("--to must point outside this repository")
    if target.exists() and any(target.iterdir()):
        raise SystemExit(f"{target} is not empty")
    for name in project.files(root):
        source = root / name
        if source.is_symlink() or source.is_file():
            (target / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target / name, follow_symlinks=False)
    project.git("init", "-q", cwd=target)
    return target


def show(_: argparse.Namespace) -> int:
    for name, part in load().items():
        here = "" if (project.root() / part["paths"][0]).exists() else " (already removed)"
        needs = f" [needs {', '.join(part['needs'])}]" if part.get("needs") else ""
        print(f"{name}{here}: {part['about']}{needs}")
    return 0


def plan(args: argparse.Namespace) -> int:
    parts = load()
    kept = selection(parts, args)
    print("KEEP")
    print("\n".join(f"  {name} ({kept[name]}): {parts[name]['about']}" for name in sorted(kept)))
    print("DELETE")
    dropped = sorted(parts.keys() - kept)
    print("\n".join(f"  {name}: {parts[name]['about']}" for name in dropped) or "  nothing")
    items = exclusive(parts, kept, "paths") + exclusive(parts, kept, "config")
    print("FILES AND SETTINGS TO DELETE")
    print("\n".join(f"  {item}" for item in items) or "  nothing")
    return 0


def apply(args: argparse.Namespace) -> int:
    parts = load()
    kept = selection(parts, args)
    if args.to:
        root = copy_to(args.to.expanduser().resolve())
    else:
        root = project.root()
        files = {item.partition("#")[0] for item in exclusive(parts, kept, "config")}
        require_recoverable([*exclusive(parts, kept, "paths"), *files])
    remove(root, parts, kept)
    print(f"kept {len(kept)} of {len(parts)} parts in {root}")
    left = mentions(root, parts)
    print("\n".join(["still mentioned, edit these lines:", *left]) if left else "no loose mentions")
    return 0


def check(_: argparse.Namespace) -> int:
    left = mentions(project.root(), load())
    print("\n".join(left) or "no loose mentions")
    return 1 if left else 0


def main() -> int:
    parser = argparse.ArgumentParser()
    menu = parser.add_subparsers(required=True)
    menu.add_parser("list").set_defaults(action=show)
    menu.add_parser("check").set_defaults(action=check)
    for name, action in [("plan", plan), ("apply", apply)]:
        command = menu.add_parser(name)
        command.set_defaults(action=action)
        choice = command.add_mutually_exclusive_group(required=True)
        choice.add_argument("--keep", nargs="+", help="keep only these and what they need")
        choice.add_argument("--drop", nargs="+", help="remove only these")
        if name == "apply":
            command.add_argument("--to", type=Path, help="tailor a copy here, leave this one alone")
    args = parser.parse_args()
    return args.action(args)


if __name__ == "__main__":
    raise SystemExit(main())
