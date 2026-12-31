import argparse
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from kit import project
from kit.clis import portable, source


def wanted_links(root: Path) -> dict[Path, str]:
    names = sorted(folder.name for folder in (root / ".claude/skills").iterdir() if folder.exists())
    return {root / f".agents/skills/{name}": f"../../skills/{name}" for name in names}


def wanted_rules(root: Path) -> dict[Path, str]:
    names = [f"rules/{file.name}" for file in sorted((root / ".claude/rules").glob("*.md"))]
    rules = portable.scoped_rules(source.load(names, ""))
    return {root / name: text for name, text in rules.items()}


def present(root: Path) -> set[Path]:
    return {*root.glob(".agents/skills/*"), *root.glob(".agents/rules/*.md")}


def problems(root: Path) -> list[str]:
    links, rules = wanted_links(root), wanted_rules(root)
    wrong = [path for path, to in links.items() if not path.is_symlink() or os.readlink(path) != to]
    wrong += [
        path for path, text in rules.items() if not path.is_file() or path.read_text() != text
    ]
    wrong += present(root) - links.keys() - rules.keys()
    return sorted(str(path.relative_to(root)) for path in wrong)


def write(root: Path) -> None:
    links, rules = wanted_links(root), wanted_rules(root)
    extra = present(root) - links.keys() - rules.keys()
    foreign = [path for path in {*links, *extra} if path.exists() and not path.is_symlink()]
    if foreign:
        names = ", ".join(sorted(str(path.relative_to(root)) for path in foreign))
        raise SystemExit(f"not made by this script, move or delete by hand: {names}")
    for path in extra:
        path.unlink()
    for path, to in links.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.unlink(missing_ok=True)
        path.symlink_to(to)
    for path, text in rules.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Share this folder's skills and rules with Codex and agy"
    )
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    root = project.root()
    if not args.check:
        write(root)
    found = problems(root)
    print("\n".join(f"{name}: out of date, run python kit/share.py" for name in found) or "shared")
    return 1 if found else 0


if __name__ == "__main__":
    raise SystemExit(main())
