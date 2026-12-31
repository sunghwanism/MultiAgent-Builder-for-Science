import json
import re
import subprocess
import sys
from collections.abc import Iterator
from fnmatch import fnmatch
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from kit import project
from kit.clis.source import fields, policy

SCRIPT = re.compile(r"(?<![\w./-])((?:skills|kit|rules)/[\w./-]+\.(?:py|toml|md))")
BARE = re.compile(r"`([\w-]+\.py)\b")


def guides() -> list[Path]:
    root = project.root()
    found = [*root.glob("skills/*/SKILL.md"), *root.glob("rules/*.md")]
    return sorted([*found, *root.glob(".claude/agents/*.md"), root / "AGENTS.md"])


def dead_paths(file: Path) -> Iterator[str]:
    root = project.root()
    text = file.read_text()
    scripts = {path.name for path in root.glob("skills/*/scripts/*.py")}
    scripts |= {path.name for path in root.glob("*/*.py")}
    linked = [name for name in SCRIPT.findall(text) if not (root / name).exists()]
    yield from (f"{name} does not exist" for name in linked)
    yield from (f"{name} is no script here" for name in BARE.findall(text) if name not in scripts)


def idle_rule(file: Path, names: list[str]) -> Iterator[str]:
    globs = fields(file.read_text()).get("paths", [])
    patterns = [f"*{glob.removeprefix('**')}" for glob in globs]
    if globs and not any(fnmatch(f"/{name}", pattern) for name in names for pattern in patterns):
        yield f"matches no file: {', '.join(globs)}"


def hook_problem() -> Iterator[str]:
    root, target = project.root(), project.target()
    prefix = "" if root == target else str(root.relative_to(target))
    command = policy(prefix)["after_edit"]["command"]
    sample = json.dumps({"tool_input": {"file_path": str(root / "kit/project.py")}})
    done = subprocess.run(
        command, shell=True, cwd=target, input=sample, capture_output=True, text=True
    )
    if done.returncode:
        yield f"exit {done.returncode} on a clean file: {done.stderr.strip()[-300:]}"


def main() -> int:
    active: list[str] = []
    names: list[str] = []
    if project.installed().is_file():
        active = json.loads(project.installed().read_text())["sources"]
        names = project.files(project.target())
    problems: list[str] = []
    for file in guides():
        title = file.relative_to(project.root())
        problems += [f"{title}: {problem}" for problem in dead_paths(file)]
        if str(title) in active:
            problems += [f"{title}: {problem}" for problem in idle_rule(file, names)]
    if project.installed().is_file():
        problems += [f"after_edit hook: {problem}" for problem in hook_problem()]
    print("\n".join(problems) or "parts: sound")
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
