import json
import re
import subprocess
import sys
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, NamedTuple

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from kit import merge, project
from kit.clis.source import fields
from kit.transcripts import COMMAND, Entry, entries, human_texts, newest_first, tool_calls

SCRIPT = re.compile(
    r"python\S*\s+(?:\./)?(?:[^\s/]+/)*(?:\.claude/|\.agents/)?skills/([\w-]+)/scripts/"
)
ORDER = ["unused", "rare", "always loaded", "too new", "kept by choice", "used"]


class Guide(NamedTuple):
    kind: str
    name: str
    path: Path
    always: bool
    standing_cost: int
    size: int
    skills: list[str]


class Use(NamedTuple):
    kind: str
    name: str
    session: str
    when: datetime


def field(text: str, name: str) -> str:
    match = re.search(rf"^\s*{name}: (.+)$", text, re.MULTILINE)
    return match[1].strip() if match else ""


def loaded_rules() -> tuple[set[Path], set[str]]:
    target = project.target()
    imports: set[Path] = set()
    for name in ("AGENTS.md", "CLAUDE.md"):
        path = target / name
        if not path.is_file():
            continue
        for _, line in merge.markdown_lines(path.read_text()):
            for given in re.findall(r"(?:^|\s)@([^\s`]+)", line):
                imports.add((target / given).resolve())
    state = project.installed()
    installed = json.loads(state.read_text()).get("sources", []) if state.is_file() else []
    return imports, set(installed)


def guides() -> list[Guide]:
    root = project.root()
    target = project.target()
    imports, installed = loaded_rules()
    groups = [
        ("skill", root.glob("skills/*/SKILL.md")),
        ("agent", root.glob(".claude/agents/*.md")),
        ("workflow", root.glob(".claude/workflows/*.js")),
        ("rule", root.glob("rules/*.md")),
        ("spec", project.path("specs").glob("*.md")),
        ("theme", project.path("themes").glob("*.md")),
    ]
    found: list[Guide] = []
    rule_dirs = [root / "rules", target / ".claude/rules", target / ".agents/rules"]
    for kind, files in groups:
        for path in sorted(files):
            if path.stem == "_template":
                continue
            text = path.read_text()
            always = kind == "rule" and (
                any(home / path.name in imports for home in rule_dirs)
                or (path.relative_to(root).as_posix() in installed and "paths" not in fields(text))
            )
            description = (
                field(text, "description") if kind in ("skill", "agent", "workflow") else ""
            )
            cost = len(text) if always else len(description)
            preloaded = field(text, "skills").strip("[]").split(", ") if kind == "agent" else []
            name = path.parent.name if kind == "skill" else path.stem
            found.append(Guide(kind, name, path, always, cost, len(text), preloaded))
    return found


def is_rule(path: Path) -> bool:
    target = project.target()
    return path.suffix == ".md" and path.parent in (
        project.root() / "rules",
        target / ".claude/rules",
        target / ".agents/rules",
    )


def tool_uses(tool: str, given: dict[str, Any], cwd: Path) -> Iterator[tuple[str, str]]:
    if tool == "Skill":
        yield "called", given.get("skill", "")
    elif tool in ("Agent", "Task"):
        yield "agent", given.get("subagent_type", "")
    elif tool == "Workflow":
        yield "workflow", given.get("name", "")
    elif tool == "Bash":
        yield from (("skill", name) for name in set(SCRIPT.findall(given.get("command", ""))))
    elif tool == "Read":
        path = cwd / given.get("file_path", "")
        if path.name == "SKILL.md" and path.parent.parent.name == "skills":
            yield "skill", path.parent.name
        if is_rule(path):
            yield "rule", path.stem
        for kind in ("specs", "themes"):
            if path.parent == project.path(kind):
                yield kind.removesuffix("s"), path.stem


def mentions(entry: Entry) -> Iterator[tuple[str, str]]:
    cwd = Path(entry.get("cwd") or project.target())
    attachment = entry.get("attachment", {})
    if attachment.get("type") == "nested_memory":
        path = cwd / attachment["path"]
        if is_rule(path):
            yield "rule", path.stem
    for text in human_texts(entry):
        yield from (("called", name) for name in COMMAND.findall(text))
    for tool, given in tool_calls(entry):
        yield from tool_uses(tool, given, cwd)


def history(known: list[Guide]) -> tuple[list[Use], dict[str, datetime]]:
    kinds = {(guide.kind, guide.name): guide for guide in known}
    uses: list[Use] = []
    sessions: dict[str, datetime] = {}
    seen: set[str] = set()
    for main in newest_first():
        for file in [main, *main.subagents()]:
            for entry in entries(file, seen):
                if "uuid" not in entry or "timestamp" not in entry:
                    continue
                when = datetime.fromisoformat(entry["timestamp"])
                sessions[main.stem] = max(when, sessions.get(main.stem, when))
                for kind, name in mentions(entry):
                    options = ["skill", "workflow"] if kind == "called" else [kind]
                    for option in options:
                        guide = kinds.get((option, name))
                        if guide is None:
                            continue
                        uses.append(Use(option, name, main.stem, when))
                        uses += [Use("skill", s, main.stem, when) for s in guide.skills if s]
    return uses, sessions


def born(path: Path) -> datetime:
    done = subprocess.run(
        ["git", "log", "--diff-filter=A", "--follow", "--format=%ct", "--", str(path)],
        cwd=project.root(),
        capture_output=True,
        text=True,
    )
    stamps = done.stdout.split()
    return datetime.fromtimestamp(int(stamps[-1]) if stamps else path.stat().st_mtime, UTC)


def judge(guide: Guide, count: int, share: float, evidence: bool) -> str:
    if guide.always:
        return "always loaded"
    if guide.name in project.setting("usage.keep"):
        return "kept by choice"
    if not evidence:
        return "used" if count else "too new"
    if count == 0:
        return "unused"
    return "rare" if share < project.setting("usage.rare_share") else "used"


def main() -> int:
    known = guides()
    uses, sessions = history(known)
    if not sessions:
        raise SystemExit("no transcripts for this project yet")
    now = datetime.now(UTC)
    rows: list[tuple[str, int, str]] = []
    for guide in known:
        mine = [use for use in uses if (use.kind, use.name) == (guide.kind, guide.name)]
        start = born(guide.path)
        chances = [name for name, last in sessions.items() if last >= start]
        used_in = {use.session for use in mine}
        days = (now - max(start, min(sessions.values()))).days
        evidence = len(chances) >= project.setting(
            "usage.minimum_sessions"
        ) and days >= project.setting("usage.minimum_days")
        status = judge(guide, len(mine), len(used_in) / max(len(chances), 1), evidence)
        last = max(use.when for use in mine).date().isoformat() if mine else "-"
        cells = [guide.name, guide.kind, status, "-" if guide.always else len(mine)]
        cells += ["-" if guide.always else f"{len(used_in)}/{max(len(chances), len(used_in))}"]
        cells += [last, guide.standing_cost, guide.size]
        rows.append((status, -guide.standing_cost, "| " + " | ".join(map(str, cells)) + " |"))
    oldest = min(sessions.values()).date().isoformat()
    print(f"{len(sessions)} sessions since {oldest}. Costs are characters.\n")
    print("| guide | kind | status | uses | sessions | last used | in every session | full text |")
    print("|---|---|---|---|---|---|---|---|")
    print("\n".join(row for _, _, row in sorted(rows, key=lambda r: (ORDER.index(r[0]), r[1]))))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
