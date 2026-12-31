import argparse
import hashlib
import json
import sys
import tomllib
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import tailor

from kit import json_merge, merge, project
from kit.clis import agy, claude, codex, source

CLIS = {"claude": claude, "codex": codex, "agy": agy}
NOT_PROJECT_CODE = [
    "/.agents/",
    "/.claude/",
    "/.codex/",
    "/AGENTS.md",
    "/CLAUDE.md",
    "/docs/code-guide.md",
]
ALWAYS = ["rules/documents.md"]


def checked_file(base: Path, file: Path) -> Path:
    relative = file.relative_to(base)
    place = base
    for part in relative.parts:
        if part == "..":
            raise SystemExit(f"{relative}: install path leaves {base}")
        place /= part
        if place.is_symlink():
            raise SystemExit(
                f"{relative}: refusing install through symlink {place.relative_to(base)}"
            )
    if file.exists() and not file.is_file():
        raise SystemExit(f"{relative}: a folder is in the place of this file")
    return file


def installed() -> dict[str, Any]:
    empty = {"keep": [], "files": {}, "blocks": [], "settings": {}}
    file = checked_file(project.root(), project.installed())
    return json.loads(file.read_text()) if file.is_file() else empty


def digest(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def current(name: str) -> str:
    base = project.target()
    file = checked_file(base, base / name)
    return file.read_bytes().decode() if file.is_file() else ""


def needs_skill_list(cli_names: list[str]) -> bool:
    if not any(not CLIS[name].SHOWS_SKILL_DESCRIPTIONS for name in cli_names):
        return False
    try:
        features = tomllib.loads(current(".codex/config.toml")).get("features", {})
    except tomllib.TOMLDecodeError:
        return True
    return features.get("omit_skill_descriptions") is not False


def block(given: source.Source, cli_names: list[str]) -> str:
    template = (project.root() / "template/AGENTS.md").read_text()
    names = {skill.name for skill in given.skills}
    lines = []
    for line in template.splitlines():
        part, separator, instruction = line.partition("|")
        if not separator or part in names:
            lines.append(instruction if separator else line)
    text = "\n".join(lines).replace("{builder}", given.prefix)
    skills = [f"- `{s.name}`: {s.fields['description'].split('. ')[0]}." for s in given.skills]
    scoped = [
        f"- {', '.join(f'`{glob}`' for glob in rule.fields['paths'])}: "
        f"`{given.prefix}/rules/{rule.name}.md`"
        for rule in given.rules
        if "paths" in rule.fields
    ]
    always = [rule.body for rule in given.rules if "paths" not in rule.fields]
    parts = [text]
    if skills and needs_skill_list(cli_names):
        parts.append("### Skills\n\n" + "\n".join(skills))
    if scoped:
        parts.append("### Read before editing these files\n\n" + "\n".join(scoped))
    return "\n\n".join(part.strip() for part in [*parts, *(f"##{body}" for body in always)])


def sources(parts: tailor.Parts, keep: list[str]) -> list[str]:
    paths = [path for name in tailor.with_needs(parts, keep) for path in parts[name]["paths"]]
    return sorted({*paths, *ALWAYS})


def wanted(
    keep: list[str], previous_files: dict[str, str]
) -> tuple[dict[str, str], dict[str, str], dict[str, Any]]:
    root, target = project.root(), project.target()
    if not root.is_relative_to(target) or root == target:
        raise SystemExit("target.root in project.toml must be a folder that contains this one")
    parts = tailor.load()
    given = source.load(sources(parts, keep), str(root.relative_to(target)))
    files: dict[str, str] = {}
    settings: dict[str, Any] = {}
    cli_names = project.setting("target.clis")
    for name in cli_names:
        for path, content in CLIS[name].files(given).items():
            if files.setdefault(path, content) != content:
                raise SystemExit(f"{path}: CLI adapters disagree on shared file content")
        settings |= CLIS[name].settings(given)
    if any(skill.name == "compact-docs" for skill in given.skills):
        destination = project.path("themes") / "_template.md"
        name = destination.relative_to(target).as_posix()
        if name in previous_files or not destination.exists():
            files[name] = (root / "docs/themes/_template.md").read_text()
    blocks = {"AGENTS.md": block(given, cli_names), ".gitignore": f"/{given.prefix}/"}
    if any(skill.name == "map-project" for skill in given.skills):
        blocks[".gitignore"] += "\n/.project-map/\n/graphify-out/"
        blocks[".graphifyignore"] = "\n".join(NOT_PROJECT_CODE)
    if "claude" in project.setting("target.clis"):
        mine = merge.outside("CLAUDE.md", current("CLAUDE.md"))
        imports = any("@AGENTS.md" in part for part in mine)
        blocks["CLAUDE.md"] = "" if imports else "@AGENTS.md"
    return files, blocks, settings


def update_settings(
    settings: dict[str, Any], previous: dict[str, Any], saved_created: list[str]
) -> tuple[dict[str, str | None], list[str], dict[str, Any], list[str]]:
    extras: dict[str, Any] = {}
    todo: dict[str, str | None] = {}
    stops: list[str] = []
    created = set(saved_created)
    for name in sorted({*settings, *previous}):
        text = current(name)
        if name.endswith(".toml"):
            try:
                merged, extra = merge.merge_toml(
                    text, settings.get(name, {}), previous.get(name, {})
                )
            except ValueError as error:
                stops.append(f"{name}: {error}")
                continue
            if merged != text:
                todo[name] = merged or None
            if extra:
                extras[name] = extra
            continue
        try:
            now = json.loads(text or "{}")
        except json.JSONDecodeError as error:
            stops.append(f"{name}: {error}")
            continue
        mine = merge.without(now, previous.get(name, {}))
        extra = settings.get(name, {})
        extras[name] = merge.added(mine, extra)
        result = merge.combine(mine, extra)
        if result != now:
            if not text:
                created.add(name)
            todo[name] = (
                None if not result and name in created else json_merge.preserve(text, now, result)
            )
    return todo, stops, extras, sorted(created.intersection(settings))


def update_blocks(
    blocks: dict[str, str], previous: list[str], digests: dict[str, str]
) -> tuple[dict[str, str | None], list[str], dict[str, str]]:
    todo: dict[str, str | None] = {}
    stops: list[str] = []
    saved: dict[str, str] = {}
    for name in sorted({*blocks, *previous, *digests}):
        current_text = current(name)
        original = merge.managed_block(name, current_text)
        if name in digests and (original is None or digest(original) != digests[name]):
            stops.append(f"{name}: managed block edited since it was installed")
            continue
        wanted = blocks.get(name, "")
        if name == ".gitignore":
            outside_lines = set(
                line for part in merge.outside(name, current_text) for line in part.splitlines()
            )
            wanted = "\n".join(line for line in wanted.splitlines() if line not in outside_lines)
        merged = merge.with_block(name, current_text, wanted)
        if original is not None and name not in previous and merged != current_text:
            stops.append(f"{name}: managed block already there without an installation record")
            continue
        if wanted:
            block = merge.managed_block(name, merged)
            if block is None:
                stops.append(f"{name}: cannot place the managed block outside a Markdown fence")
                continue
            saved[name] = digest(block)
        if merged != current_text:
            todo[name] = merged or None
    return todo, stops, saved


def changes(keep: list[str]) -> tuple[dict[str, str | None], list[str], dict[str, Any]]:
    old = installed()
    files, blocks, settings = wanted(keep, old["files"])
    todo: dict[str, str | None] = {}
    stops: list[str] = []
    for name in sorted({*files, *old["files"]}):
        text, now = files.get(name), current(name)
        there = (project.target() / name).exists()
        if there and name not in old["files"] and now != text:
            stops.append(f"{name}: already there and not written by the builder")
        elif now and name in old["files"] and digest(now) != old["files"][name] and now != text:
            stops.append(f"{name}: edited since it was installed")
        if text != (now or None):
            todo[name] = text
    block_todo, block_stops, block_digests = update_blocks(
        blocks, old["blocks"], old.get("block_digests", {})
    )
    todo.update(block_todo)
    stops.extend(block_stops)
    settings_todo, settings_stops, extras, created = update_settings(
        settings, old["settings"], old.get("created_settings", [])
    )
    todo.update(settings_todo)
    stops.extend(settings_stops)
    state = {
        "keep": keep,
        "sources": sources(tailor.load(), keep),
        "files": {name: digest(text) for name, text in files.items()},
        "blocks": sorted(block_digests),
        "block_digests": block_digests,
        "settings": extras,
        "created_settings": created,
    }
    return todo, stops, state


def show(todo: dict[str, str | None], stops: list[str]) -> None:
    print(f"TARGET {project.target()}")
    for name, text in todo.items():
        verb = "remove" if text is None else "change" if current(name) else "create"
        print(f"  {verb} {name}")
    print("\n".join(["STOPPED BY", *(f"  {stop}" for stop in stops)]) if stops else "no conflicts")


def main() -> int:
    parser = argparse.ArgumentParser()
    menu = parser.add_subparsers(dest="command", required=True)
    for name in ("plan", "apply"):
        menu.add_parser(name).add_argument("--keep", nargs="+", help="default: as installed")
    menu.add_parser("status")
    args = parser.parse_args()
    keep = getattr(args, "keep", None) or installed()["keep"]
    if not keep:
        raise SystemExit("nothing installed yet: choose parts with --keep")
    todo, stops, state = changes(keep)
    show(todo, stops)
    if args.command == "status":
        return 1 if todo or stops else 0
    if args.command == "apply":
        if stops:
            raise SystemExit("nothing written: settle these files with the human first")
        base = project.target()
        state_file = checked_file(project.root(), project.installed())
        destinations = {name: checked_file(base, base / name) for name in todo}
        for name, text in todo.items():
            file = checked_file(base, destinations[name])
            if text is None:
                file.unlink()
                continue
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_bytes(text.encode())
        checked_file(project.root(), state_file)
        state_file.parent.mkdir(parents=True, exist_ok=True)
        state_file.write_text(json.dumps(state, indent=2) + "\n")
        print(f"wrote {len(todo)} files")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
