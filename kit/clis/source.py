import json
import re
import tomllib
from pathlib import Path
from typing import Any, NamedTuple

from kit import project

FRONT = re.compile(r"---\n(.*?)\n---\n", re.DOTALL)
OWN_PATH = re.compile(
    r"(?<![\w./-])("
    r"(?:skills/[\w-]+|kit|rules|intent|template|docs/custom|docs/changes)/(?:[\w./-]*\w)?"
    r"|docs/(?:themes|specs)/_template\.md|(?:project|team|intent)\.toml)"
)


class Document(NamedTuple):
    name: str
    fields: dict[str, Any]
    body: str
    text: str


class Source(NamedTuple):
    prefix: str
    skills: list[Document]
    agents: list[Document]
    rules: list[Document]
    workflows: list[Document]
    styles: list[Document]
    policy: dict[str, Any]
    mcp: dict[str, Any]


def value(text: str) -> Any:
    if text.startswith("["):
        return [item.strip().strip("\"'") for item in text.strip("[]").split(",") if item.strip()]
    return text.strip("\"'")


def fields(text: str) -> dict[str, Any]:
    match = FRONT.match(text)
    found: dict[str, Any] = {}
    key = ""
    for line in match[1].splitlines() if match else []:
        if line.lstrip().startswith("- "):
            found[key] = [*(found[key] or []), value(line.lstrip()[2:])]
        else:
            key, _, given = line.partition(":")
            found[key] = value(given.strip())
    return found


def prefixed(text: str, prefix: str) -> str:
    return OWN_PATH.sub(rf"{prefix}/\1", text) if prefix else text


def document(path: Path, name: str, prefix: str) -> Document:
    text = prefixed(path.read_text(), prefix)
    return Document(name, fields(text), FRONT.sub("", text, count=1).strip() + "\n", text)


def policy(prefix: str) -> dict[str, Any]:
    text = (project.root() / "template/policy.toml").read_text()
    return tomllib.loads(text.replace("{builder}", prefix or "."))


def load(paths: list[str], prefix: str) -> Source:
    root = project.root()
    files = [root / name for name in paths]

    def under(folder: str, suffix: str) -> list[Document]:
        home = root / folder
        chosen = [file for file in files if file.parent == home and file.suffix == suffix]
        return [document(file, file.stem, prefix) for file in sorted(chosen)]

    skills = [
        document(folder / "SKILL.md", folder.name, prefix)
        for folder in sorted(files)
        if folder.parent == root / "skills"
    ]
    config = root / ".mcp.json"
    mcp = json.loads(config.read_text()).get("mcpServers", {}) if config.is_file() else {}
    permissions = policy(prefix)
    if not any(skill.name == "compact-docs" for skill in skills):
        del permissions["after_compaction"]
    return Source(
        prefix,
        skills,
        under(".claude/agents", ".md"),
        under("rules", ".md"),
        under(".claude/workflows", ".js"),
        under(".claude/output-styles", ".md"),
        permissions,
        mcp,
    )
